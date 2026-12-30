# The companion side

Luna is two things in one program: an assistant that does jobs (files,
the shell, mail, home, search, games), and a companion persona with moods,
an avatar on screen, and reactions to what you do. This page is the whole companion
side in one place - what each part does, how they connect, the exact
numbers, every mood, touch and gesture there is, and how to change any
of it. The deeper pages it draws on are [Moods](moods.md) (the mood
engine's reasoning), [Portrait](portrait.md) (models, framing, the
debug viewer), [Gestures](gestures.md) and [Toys (18+)](toys.md).

One rule runs through all of it: **mood colours tone, never
capability.** There's no mood with fewer tools or less help, only moods
with a drier, softer, sulkier or more forward tone. The one
deliberate exception is walking away, and even then alarms, reminders
and stop words still work.

## Contents

- [How it fits together](#how-it-fits-together)
- [Where everything lives](#where-everything-lives)
- [Personality: agent.json](#personality-agentjson)
- [One turn, companion side](#one-turn-companion-side)
- [The mood engine](#the-mood-engine)
- [Reading the exchange](#reading-the-exchange)
- [Arousal](#arousal)
- [The grudge row](#the-grudge-row)
- [Walking away](#walking-away)
- [Heavy moments](#heavy-moments)
- [Streams where lewd isn't allowed](#streams-where-lewd-isnt-allowed)
- [Every mood](#every-mood)
- [Quick feelings](#quick-feelings)
- [What shows on the portrait](#what-shows-on-the-portrait)
- [Touch](#touch)
- [Every gesture](#every-gesture)
- [Turning the avatar round](#turning-the-avatar-round)
- [The avatar's clothes](#the-avatars-clothes)
- [Sounds and pronunciation](#sounds-and-pronunciation)
- [Stream chat](#stream-chat)
- [Making your own: the pose studio](#making-your-own-the-pose-studio)
- [Settings reference](#settings-reference)
- [Recipes](#recipes)
- [When something's off](#when-somethings-off)

## How it fits together

```
 agent.json (the persona) ───────────────────────────┐
                                                      ▼
 the clock, the day, how long you've been  ──►  MOOD ENGINE  ──► two lines in the system prompt
 at it, how long you were gone, the GPU,        (mind/mood/,          a tint on the voice (speed, pitch)
 stream chat, errors, barge-ins                 moods.json)      the face, idle moves, emotes ──► PORTRAIT
                                                   ▲  ▲                                          │
 after every reply: one small model call  ─────────┘  │                                          │
 reads your message + the reply (warmth, energy,      │                                          │
 a feeling, how flirty) ── arousal, grudge, walk-away │        you click the avatar ── touch reaction ◄┘
                                                      │        (touch.json + gesture files)
                                                      │                  │
                                                      └── touch talk ◄───┘  (one spoken line)
```

- **The mood engine** is the core: the emotion (two dials, energy and
  warmth, plus the grudge row below), arousal as a separate track
  beside it, and the rules that move them.
- **Everything visible follows the mood**: the prompt lines, the
  voice tint, the face, the idle moves, which emotes pop up,
  the touch reactions.
- **The portrait feeds back in**: touches are sent to the model, and the
  reply to a touch is read like any exchange, so a poke can raise or
  lower warmth.

## Where everything lives

| File | What it holds |
|---|---|
| `agent/agent.json` | The persona's name, personality, tone, traits, rules, who you are, and how to pronounce its cat sounds |
| `agent/moods.json` | Every mood: its name, its prompt lines, face, voice, idle moves, emote; arousal's bands; the grudge row; quick feelings; walk-away lines |
| `agent/mood.json` | Where the dials are right now (saved after every turn, so a restart picks up where they were) |
| `mind/mood/` | The engine, one file per job: `core.py` the state, `drift.py` the dials moving, `exchange.py` what a turn did (arousal, grudge, spanks), `walkaway.py`, `show.py` (label, prompt line, face, portrait), `saving.py` |
| `mind/mood/appraise.py` | The exchange reading: the one side question that asks how a turn landed |
| `mind/mood/files.py` | Loads and checks `agent/moods.json`, with built-in moods if it's broken |
| `config.json` → `"mood"` | On/off, intensity, the resting values, what shows where (see [Settings](#settings-reference)) |
| `portrait/touch.json` | The reaction when each part of the avatar is clicked, per mood |
| `portrait/gestures/*.js` | Every gesture: one file each, data only |
| `portrait/sounds/` | The sound clips (`source/` inside is not in git) |
| `life/touches.py` | Touch talk: the one spoken line when you touch the avatar |
| `life/gestures.py` | How replies set gestures off (tags, meaning, keywords) |
| `portrait/viewer/` | The portrait page itself, the debug viewer and the pose studio |

## Personality: agent.json

```json
{
    "name": "Luna",
    "nickname": "Echo",
    "user": {"name": "Ryan", "pronouns": "he/him"},
    "personality": "You are Luna: a flirty, affectionate cat-girl AI ...",
    "tone": "Intimate and playful, like talking to someone you're into ...",
    "traits": ["Flirts constantly; calls the user pet names", "..."],
    "rules": ["Clarity over comfort", "...", "Use nya/meow/mrrp or a trailing ~ at most once every few replies"],
    "pronounce": {"nya": "/njˈɑ/", "mew": "/mjˈu/", "meow": "/miˈW/", "mrrp": "/mˈɜɹp/"},
    "user_preferences": {"favorite_color": "Purple", "nicknames": ["Senpai"], "avoid": ["excessive disclaimers"]}
}
```

| Field | What it does |
|---|---|
| `name` | The persona's name everywhere: prompts, the header, what chat must say to get the agent's attention |
| `nickname` | A second name that also counts as addressing the agent |
| `user` | Your name and pronouns. Every prompt line that mentions you ("when he asks...") uses these. No pronouns, or ones it can't read, means he/him; `"they"` and three custom words (`xe/xem/xyr`) work |
| `pronouns` | Optional: the persona's own pronouns, written the same way (`"he/him"`, `"they/them"`, `"it/its"`, `"xe/xem/xyr"`). See [Pronouns and words for clothes](#pronouns-and-words-for-clothes) |
| `personality` | The core of the system prompt: the persona, in a sentence or two |
| `tone` | How the persona sounds |
| `traits` | Habits, one per line |
| `rules` | Hard lines for how the persona talks. Small models are bad at counting across replies, so "at most once every few replies" style rules are followed loosely |
| `pronounce` | Words the voice says wrong, with the phonemes to use instead (see [Sounds and pronunciation](#sounds-and-pronunciation)). Only the voice uses this; the screen shows the word as written |
| `user_preferences` | What you like: what to call you, nicknames, things to avoid, anything else. Any keys you want; each becomes a line in the prompt on your own turns ("nicknames: Senpai"), never a guest's, and feeds the profile the model writes about you. Older installs kept this in `memory.json`; that copy is still read until you move it here |

The **mood line** is added on top of this every turn - agent.json is
the persona, the mood is the current state.

**Editing it without hunting for the file:** the settings page
(`/settings`) has **Personality** at the top: agent.json as plain text,
exactly as the file holds it. **Save** (or Ctrl+S) checks it first: a
JSON mistake is pointed out by line and column, and a file with no
`personality`, or `traits` and `rules` that aren't lists of text, isn't
saved. The old file goes to `agent/backups/` and the new one is used
from the next turn, no restart. The name in the terminal's header
changes at the next start. If you edited the file by hand while the page
was open, Save refuses rather than overwrite it: **Reload** first.

## One turn, companion side

What happens around a reply, in order:

1. **Before the model is called**, the system prompt gets:
   - the **mood line** for where the dials are (in a public chat turn -
     stream or Discord - a mood marked `private` is swapped for the
     nearest one in its row that isn't);
   - in tags mode on a 3D model, the **gesture line**: a few gesture
   names that fit the mood, and in clothes tags mode the clothes tags
   that fit what the avatar has on. Private ones only in your own turns; lewd
     ones not while a tame stream is live.
2. **The model replies.** Any `[gesture]` or clothes tags it wrote are
   stripped from the text and played on the portrait. Actions in the reply (`*giggles*`) can
   set gestures off by their keywords too.
3. **The voice** gets the mood's speed and pitch tint, and the
   `pronounce` table is applied just before the text goes to Kokoro.
4. **After the reply**, on a background worker (the turn never waits
   for it), one small model call reads your message and the reply:
   how warm your message was, whether it raised or lowered energy,
   whether it was hostile, a quick feeling, how flirty it was. That
   moves the dials, may show a feeling on the avatar's face, moves arousal up
   or below zero, may start or end a grudge, and counts toward walking away.
5. **The turn closes**: both dials drift a step back toward their
   resting values, and the free signals (time, session length, tempo, the
   machine, the day, stream chat) nudge them.
6. **The portrait is told** the new mood: label, row, dials, arousal,
   face, idle moves, emote, and whether lewd is being held back.

## The mood engine

### Two dials, four rows, the grudge row

Energy and warmth each run from −1 to +1. Where they sit picks a cell:

|                | tired | even | wired |
|----------------|-------|------|-------|
| **very warm** (≥ 0.66) | snug | affectionate | playful |
| **warm** (0.35 – 0.66) | sleepy | happy | excited |
| **neutral** (−0.20 – 0.35) | tired | calm | focused |
| **cool** (< −0.20) | sad | annoyed | mad |
| *grudge*       | sulky | hurt | furious |

Energy's bands break at **−0.20** and **0.35** (tired / even / wired).
The edges live in `agent/moods.json` (`energy.edges`, `warmth.edges`),
so you can move them.

**The label sticks.** A dial has to clear an edge by **0.07** before the
label changes, so resting near an edge doesn't flicker between two
moods. Arousal's bands stick the same way.

### The resting values

**Energy** follows the clock. These are the anchors, interpolated in
between:

| Hour | 0 | 2 | 4 | 6 | 8 | 10 | 13 | 16 | 19 | 22 |
|---|---|---|---|---|---|---|---|---|---|---|
| Energy baseline | +0.25 | +0.05 | −0.35 | −0.55 | −0.15 | +0.20 | +0.30 | +0.35 | +0.45 | +0.40 |

From that, for every turn and for time's settling alike:

- **Hours at it** pull the target down by **0.06 per hour**, capped at
  **0.35**, so a marathon bottoms out instead of going through the floor.
  The sitting counts from when you came back after a break of 30
  minutes or more, not from launch, and a break is rest: while nobody's
  talked for 30 minutes there's no drag at all.
- **Warmth above rest** lifts it: half of however far warmth is above
  its resting point.
- Intensity scales the whole target.

**Warmth** rests at `mood.warmth` (**0.2**, the middle of the calm row:
tired, calm or focused, depending on her energy). Good conversation lifts
her into happy and warmer, and with nothing going on she settles back. As
intensity drops toward 0 the resting point slides toward plain calm (0.1).

### Drift

Every turn of yours (typed, spoken or from a station) both dials move a
step toward their resting values. The step is `mood.recovery` (**0.25**): a
quarter of the way.

Time does it too, turns or not, checked every minute: warmth above its
resting point and energy away from the hour's halve every
`mood.settle_minutes` (**45**). Arousal has its own timing
([Arousal](#arousal)). Warmth below rest climbs back the same
way at `mood.forgive` of that speed, and never past a grudge's ceiling.

Warmth drifts **asymmetrically**: coming back **down** from warmth you
built up takes only **0.4** of the step, or the drift ate every kind word
the turn after it landed. Coming back **up** from below the resting
warmth takes `mood.forgive` of it (**0.5**), and while it's down there
kind words count at that rate too: a low warmth takes a while to raise
again. Above the resting warmth, kind words count in full. An apology
still ends a grudge on the spot, and time away still heals at the old
rate.

Hostility lands hard: `mood.hurt` (**2**) doubles what a hostile message
takes off warmth, so the first insult drops it to cool, the second starts
a grudge (sulky to furious by the energy) and the third
walks the agent out. Both ease off as `mood.intensity` drops toward 0, where
nothing is held.

### The free signals

| Signal | What it does |
|---|---|
| Time of day | The energy baseline above |
| Day of week | Friday evening lifts, Monday morning doesn't; weekends rest warmer |
| Hours at it | Lowers the energy target, 0.06/hour of this sitting (since your last 30-minute break), capped at 0.35 |
| How long you were gone | Under 25 s between turns: +0.06 energy, +0.04 warmth (fast back-and-forth). Under 30 min: nothing. Under 3 h: +0.05 / +0.05. Longer: more energy for most of a day away, more warmth for a day or more (a reunion) |
| The GPU | Sampled every couple of minutes while waiting. Pinned for hours means you were around, just busy: a little livelier, a little less fond than being truly out |
| Stream chat | A busy room is company, a dead one is a quiet night |
| Errors | A failed turn is dispiriting; a run of them compounds |
| A clean run | Every 10 turns without an error: +0.05 warmth, +0.03 energy |
| Barge-in | Being talked over repeatedly lowers energy |

All of them are multiplied by `mood.intensity` (0 to 2).

### Saved across restarts

The dials, arousal and any grudge are saved to `agent/mood.json` after
every turn and restored at launch, wound down by however long Luna was
off, the same as if it had sat idle that long.
Five minutes later the values are where they were; tomorrow, last night's mood is
gone.

## Reading the exchange

The one mood signal that costs anything: a short model call after each
of **your** turns (stream chat doesn't count toward your dials). It
returns six fields; an everyday message reads:

```
0 = = none 0 normal
```

Where the model server can hold a reply to a JSON schema (llama.cpp, LM
Studio), the six fields are asked for as JSON, each from a fixed list
(`{"affection": 0, "energy": "=", "warmth": "=", "feeling": "none",
"flirt": 0, "heavy": "normal"}`), so no model can put a field in the wrong
place. A server that turns the schema down, or a reply that isn't the
JSON, gets the plain line from then on, read by position as below. The log
line shows the same six fields either way.

Fields 1, 3, 5 and 6 rate **your message alone**; the reply only feeds
energy and the feeling. `/mood check [n]` compares the old prompt with
this one over your last n exchanges.

| # | Field | Values |
|---|---|---|
| 1 | How warm **your** message was | 0 neutral / businesslike / blunt (swearing isn't unfriendly by itself), 1 polite warmth, 2 clear affection or praise, 3 strong affection |
| 2 | Energy | `-` draining, `=` no change, `+` lively |
| 3 | Warmth | `-` only for real hostility aimed at the agent, `=`, `+` |
| 4 | A feeling | one of the [quick feelings](#quick-feelings), or none |
| 5 | How sexual your message was | 0 not, affection included (hugs, cuddles, a kiss), 1 flirting with a sexual edge, 2 openly sexual, `done` a sexual moment just finished, -1 off-putting (gross, creepy or jarring) |
| 6 | How heavy your message was | normal, rough or heavy (see heavy moments) |

What each does:

- **Warmth rating** → warmth **+0.08 / +0.18 / +0.30** for 1 / 2 / 3, and
  energy 0.45× that. Repeats taper: each kind word in a row is divided
  by (1 + 0.4 × how many came recently), so the fifth "love you" is
  worth about a third of the first. It recovers as turns pass.
- **Energy / warmth marks** → energy ±0.06, warmth +0.05 or **−0.08**.
- **Feeling** → shown on the avatar's face for a few seconds (and its gesture
  and emote), then a small push to the dials.
- **Flirt** → builds arousal, or `-1` drops it below zero (next section).
- **Hostile** (`-` warmth) → drops arousal below zero, a further **−0.27** warmth, may
  start a grudge, and counts toward walking away.
- **Rating 3** → hearts beside the avatar's head, unless the feeling already
  brought its own emote (`compliment` in moods.json).

If the call fails, times out or answers in the wrong shape, nothing
happens. `mood.affection false` turns it off - and with it arousal, the
grudge and walking away, since they all come from this reading.

## Arousal

A separate track from the emotion, from −1 to +1. Its bands, each side
of zero, start at **0.10**, **0.35** and **0.65**: slightly aroused,
aroused, very aroused above zero; slightly put off, put off, very put
off below.

| What | Arousal |
|---|---|
| A flirty message (field 5 = 1) | **+0.10** × the warmth rate × `mood.arousal_build` (**1**) |
| An openly sexual one (field 5 = 2) | **+0.18** × the warmth rate × `mood.arousal_build` |
| A clearly affectionate one (rating 2+) during a scene | **+0.04** × the warmth rate |
| The warmth rate | 0.75 + 0.5 × warmth, between 0.25 and 1.25 |
| After each flirty message | held for **5 minutes**; 3 ordinary messages in a row end the hold |
| Time, once the hold has ended | halves every `mood.arousal_minutes` (**15**) |
| A finish (field 5 = `done`) | a quarter kept, the hold ends, energy **−0.15** |
| Something off-putting (field 5 = −1) | **0.45 below zero** at once, from wherever it was |
| A hostile message | **0.5 below zero** at once |
| Walking away | at least **0.65 below zero** |
| Below zero, with time | halves toward zero every `mood.put_off_minutes` (**3**) |
| Below zero, an ordinary message | **+0.08** toward zero; a kind one or an apology **+0.20** |
| During a grudge | can't go above 0 |

Below zero it only comes back to zero; above zero has to be built again
by flirting. Your `*actions*` count toward field 5, not only what you
say: in a roleplay that's where most of it is. A small model doesn't
always keep the six fields in order ("3 + = 2 2 5 normal"); when the
slot before the last word isn't a score, field 5 is read where it should
be. A bare `-` in that slot is read as −1, never as a hostile warmth.

**What the prompt says:** a second line after the emotion's. Aroused: "*You're
aroused: you're openly into it. Let that colour what you're in the mood
for. Don't announce it unasked. Practical requests still get done.*"
Neither, after flirting in the last 30 minutes: "*You're not aroused
right now. Flirting can get you there; pushed straight into sex, you'd
slow it down your own way. No lecture.*" Neither otherwise: no line at
all, so a conversation with no flirting in it says nothing about arousal. Put off: "*You're put off: you're not interested right now.
Pushed for sex or intimate roleplay now, you're not interested: say so
your own way. No lecture.*"

**On the portrait:** two layers. The emotion's face, with the band's
`face` laid over it part by part (the stronger of the two; a negative
number takes that much off the emotion's: put off loses the smile, the
blush and the hearts). Sleepy and aroused is sleepy eyes with a blush. A
band's `voice` and `emote` replace the emotion's while it lasts.

**Lewd:** bands marked `"lewd": true` (aroused and very aroused). That's
when gestures marked `lewd: true` play, `aroused` touch reactions answer
and clothes can come off. While
warmth is cool, the aroused bands show as neither. With moods switched off,
lewd gestures and clothes are allowed (never on a tame stream).

**Tags:** gestures, idles and touch reactions match on the mood's tags,
most specific first: arousal's words (very aroused, aroused, slightly
aroused), the emotion by name, `grudge`, then the warmth band. An arousal
word matches that band and stronger.

To make lewd impossible, remove `"lewd": true` from the bands in the
`arousal` block of `agent/moods.json`.

## The grudge row

**Getting in:** a hostile message while warmth is already cool (warmth
below −0.20), or one that knocks it there. It lasts `grudge.minutes`
(**20**); another insult restarts the clock.

**While it runs:**

- Warmth can't rise above **−0.25** (just under the cool edge) - not by
  drift, not by small kindnesses.
- Arousal can't go above 0.
- The prompt says: *you're holding a grudge. Let it show - short, prickly,
  not warm. Grumble at requests; you may refuse what isn't urgent until
  you get an apology, but alarms, reminders, safety and anything urgent
  always get done. A real apology ends it.*
- Sulky, hurt or furious by energy.

**Getting out:** a real apology or clear warmth (rating 2+, or a `+`
warmth mark) ends it on the spot and raises warmth **+0.10**. Otherwise the
timer does. Making up also works while the agent has walked away.

## Walking away

Real hostility (the reading's `-` warmth) **3 times in a row**
(`mood.walk_away_after`) and the agent stops replying for **10 minutes**
(`mood.walk_away_minutes`). A warm exchange clears the count, and half
an hour without another hostile one wipes it.

- One line from `walk_away.lines` is spoken, then nothing: no replies
  and no model calls.
- On the portrait the avatar crosses its arms and turns its head away (`sulk`)
  with `walk_away.face`, holding it with no idle moves.
- Alarms and reminders still ring, in character but curt
  (`walk_away.prompt`). Stop words still stop toys. Discord gets "(Luna
  isn't talking right now.)", with the persona's name.
- It ends when the time's up, or sooner if what you say reads as
  making up. `/mood reset` ends it at once.
- `mood.walk_away false` turns it off.

## Heavy moments

When the exchange reading rates your message as a really hard time, the
prompt changes. The reading's sixth word (`normal`, `rough`, `heavy`) is read by
meaning; `heavy` counts at once, `rough` after two in a row, and two
normal messages step it back down, and two quiet hours clear it. While it lasts the prompt gets one line
about being present: listen more than fix, no advice or lectures unless
asked, follow your lead. Nothing else changes: the dials, arousal,
the grudge and walking away carry on as they are, and the model takes it from there.
Tasks the agent set itself still get done, with a gentle word after.
Only your own messages count, never in front of a guest,
never in stream chat. `/mood` shows it, `/mood reset` clears it, and the
wording and switch are the `"heavy"` block in `agent/moods.json`
([Moods](moods.md#heavy-moments)).

## Streams where lewd isn't allowed

Twitch and YouTube each have `"lewd": false` by default. While either
is live with it off:

- arousal **shows as neither**: no arousal line in the prompt, no
  arousal face, tags or touch reactions on the portrait;
- gestures marked `lewd: true` never play and aren't offered;
- the value keeps going underneath, so when the stream stops it's
  where it was.

pomf, IRC and Discord hold nothing back. `/mood` says arousal is "shown as
none while twitch is live". Allow it per channel:

```json
"twitch": { "lewd": true }
```

## Every mood

Generated from `agent/moods.json`. Face values are 0-1 (`lids` is the
half-lidded look); voice is a speed multiplier and a pitch shift in
semitones, capped at ±7% and ±0.45 at run time. Each mood has two or
more lines - a fresh one is picked each time the state is entered.

| Row | Mood | Energy | Prompt line (one of) | Face | Voice | Idle moves | Emote |
|---|---|---|---|---|---|---|---|
| very warm | **snug** | tired | sleepy, cozy and snug | relaxed 0.4, happy 0.3 | ×0.96, -0.25 st | finger_poke, music_sway, shy, stretch | - |
| very warm | **affectionate** | even | warm and affectionate | happy 0.4, relaxed 0.2, blush 0.1 | - | arch_stretch, bounce, shy, stretch, tuck_hair | - |
| very warm | **playful** | wired | playful and full of mischief | happy 0.45 | ×1.03, +0.25 st | wink | - |
| warm | **sleepy** | tired | sleepy and comfortable | relaxed 0.35, happy 0.15 | ×0.95, -0.3 st | stretch | - |
| warm | **happy** | even | happy and at ease | happy 0.3, relaxed 0.1 | - | bounce, music_sway, tuck_hair | - |
| warm | **excited** | wired | excited and enjoying this | happy 0.45 | ×1.05, +0.35 st | bounce, dance | - |
| neutral | **tired** | tired | tired | sad 0.3, relaxed 0.15 | ×0.95, -0.3 st | stretch | - |
| neutral | **calm** | even | calm, nothing much either way | happy 0.06 | - | finger_fidget, look_around, music_sway, standing_split | - |
| neutral | **focused** | wired | focused and interested | happy 0.12 | ×1.03, +0.2 st | finger_fidget, look_around, look_hand | - |
| cool | **sad** | tired | sad and worn out | sad 0.7, angry 0.1 | ×0.95, -0.35 st | hands_on_chest | - |
| cool | **annoyed** | even | annoyed and not in the mood for much | angry 0.35, sad 0.1 | - | look_hand | anger |
| cool | **mad** | wired | mad and wound up | angry 0.85 | ×1.04, +0.2 st | look_hand | anger |
| grudge | **sulky** | tired | sulking and short with him, not over it | sad 0.5, angry 0.25 | ×0.95, -0.35 st | hands_on_chest | - |
| grudge | **hurt** | even | hurt and cool with him; he hasn't made it right | sad 0.55, angry 0.3 | - | shrug | - |
| grudge | **furious** | wired | furious with him and not hiding it | angry 0.9 | ×1.05, +0.25 st | hands_on_chest | anger |

And arousal's bands, laid over whichever of those is current (a negative
face number takes that much off the mood's):

| Band | Line | Face | Voice | Idle moves | Emote | Lewd |
|---|---|---|---|---|---|---|
| **slightly aroused** | it colours how you talk, but you don't push it | blush 0.25 | - | - | - | - |
| **aroused** | you're openly into it | blush 0.55, lids 0.5 | - | bounce, cup_breasts, look_back, shy, touch_self, tuck_hair, wink | hearts | yes |
| **very aroused** | it's most of what you're thinking about | blush 0.85, lids 0.65 | ×1.03, +0.1 st | the aroused ones | hearts | yes |
| **slightly put off** | something cooled you off a little | angry 0.1, happy −0.1, blush −0.2 | - | - | none | - |
| **put off** | you're not interested right now | angry 0.25, sad 0.1, happy −0.25, blush −0.5, lids 0.15 | - | - | none | - |
| **very put off** | that killed the mood completely | angry 0.45, sad 0.15, happy −0.4, blush −1, lids 0.35 | - | cold_shoulder | none | - |

The face is scaled by `mood.intensity`. **Idle moves** are picked half
the time an idle move plays (the other half from the
gestures marked idle). A mood's **emote** pops up every 3-6 minutes.

## Quick feelings

A feeling is the fourth field of the exchange reading: it shows on the avatar's
face for a few seconds, plays its gesture and emote, then nudges the
dials. Add one to `feelings` in `agent/moods.json` and the model is
offered it on the next turn.

| Feeling | Face | Gesture | Emote | Nudge (energy, warmth) |
|---|---|---|---|---|
| happy | happy 0.7 | - | - | +0.03, +0.03 |
| laughing | happy 1.0 | bounce | - | +0.06, +0.04 |
| surprised | surprised 0.7 | - | - | +0.05, +0 |
| embarrassed | happy 0.3, blush 1.0 | shy | sweat | +0, +0.03 |
| touched | happy 0.5, relaxed 0.4, blush 0.5 | - | hearts | +0, +0.06 |
| playful | happy 0.4, blush 0.4, lids 0.5 | wink | - | +0.04, +0.03 |
| curious | surprised 0.25, happy 0.15 | - | question | +0.03, +0 |
| confused | surprised 0.2, sad 0.15 | - | question | +0, +0 |
| sad | sad 0.7 | - | - | -0.05, +0 |
| annoyed | angry 0.5 | - | anger | +0.02, -0.04 |

## What shows on the portrait

| Part | What drives it |
|---|---|
| **Face** | The mood's `face` (scaled by intensity), plus quick feelings and gesture faces on top. A mood's `lids` comes in glances - every 8-20 s the eyes lower for a few seconds - because held all the time it reads as sleepy. Blinks on top |
| **Blush** | Moods, feelings, gestures and touch reactions all raise it; the strongest wins |
| **Idle moves** | Every 20-40 s while idle, half from the mood's `idle` list, half from gestures marked idle. Full-body-only ones wait for full-body framing |
| **Emotes** | hearts, sweat, anger, question: from feelings, compliments, touch reactions and the mood's own `emote`. One at a time, at least 30 s apart (a mood's own every 3-6 min) |
| **Voice** | The mood's `voice`, capped |
| **Tail** | Wags on happy gestures; gestures can swish it (`wag`) or lift and hold it (`tail_up`) |
| **Tears, drool** | From gestures and sad moods (tears when `sad` > 0.55 for a while) |

`mood.face`, `mood.gestures`, `mood.emotes` and `mood.voice` switch each
part off on its own.

## Touch

Click (or tap) a part of the avatar on the portrait. A ray from the camera
finds the bone under the cursor and names the zone: **head, nose,
mouth, neck, chest, arms, tummy, back, groin, butt, legs, tail** (tail
only on models with tail bones). It works from any angle, so turned
round, a click on its back really is its back.

**Which reaction plays** - `portrait/touch.json` has a reaction per zone
per key, checked in this order:

1. **arousal**: `very aroused`, then `aroused`, then `slightly aroused`
   (or the put off ones), if the zone has one;
2. the **mood name** (`playful`, `furious`...);
3. `grudge`, while a grudge is running;
4. the **warmth band**: `cool`, `neutral`, `warm`, `loving` (very warm).
   With no `aroused` entry it falls back to the mood and band, with no
   `grudge` entry to `cool`.

A reaction can have **gestures** (one picked at random), a quick
**face** (with `seconds` to hold it), an **emote**, and an **ears**
twitch. **Gesture files join in on their own**: a gesture with
`touch: ['legs']` and `moods: ['warm']` is added to that zone's choices
in those moods, without touching `touch.json`. It joins for the tag the
zone answers from (very aroused, the chest answers from `aroused`, so a
`loving`-tagged gesture stays out). Gestures marked `lewd: true` only join
while arousal is in a lewd band.

- **Cooldown:** 1.5 s between touch reactions.
- **Too much:** 5 touches within 8 s gets a "that's enough" reaction
  (`too_much_reaction`): cool → arms crossed and angry, warm → flustered,
  aroused → blush and hearts.
- **Touches add up** (`build` and `soft`): in the `aroused` reactions, at
  tired energy, the chest, tummy, groin, back and legs take three touches before
  the full reaction (two at even energy, one at wired). Before
  that the avatar settles into it: `sleepy_lean`, `hand_over` (chest) or a
  `squirm`, on the first touch, then just the face. See
  [portrait](portrait.md).
- **Hover** (debug viewer): the cursor shows the zone and what it would
  do in the current mood, and how far a touch has built up.

Every zone, every mood, as it stands (`*` = a gesture that tagged
itself in; the emote in brackets):

| Zone | cool | neutral | warm | loving | aroused | grudge |
|---|---|---|---|---|---|---|
| **head** | shrug, pat_hmph* | bashful, pat_lean* | bashful, pat_lean* | bashful, pat_lean*, pat_nuzzle* (hearts) | bashful, pat_nuzzle* (hearts) | shrug, huff*, pat_hmph* (anger) |
| **nose** | surprise | surprise, boop* | wink, boop* | wink, boop* (hearts) | nose_tease | shrug (anger) |
| **mouth** | shh | shy, say_ah* | blow_kiss, say_ah* | blow_kiss, beckon_kiss*, say_ah* (hearts) | blow_kiss, finger_lips*, open_wide* (hearts) | shh |
| **chest** | hands_on_chest (anger) | shy | bashful | bashful, beckon_kiss* | cup_breasts | hands_on_chest (anger) |
| **tummy** | shrug | surprise | giggle, bounce | giggle, bashful | giggle, bashful | shrug, huff* |
| **groin** | shy (anger) | shy | bashful | bashful | touch_self, climax*, hand_stroke*, masturbate* | hands_on_chest (anger) |
| **legs** | step_back* | standing_split, knee_lift* | knee_lift*, weight_shift* | weight_shift* (hearts) | leg_hold, squirm, knee_lift (hearts) | step_back, huff (anger) |
| **butt** | step_back (anger) | surprise | shy | bashful (hearts) | sultry_beckon, wink, bend_over* (hearts) | huff (anger) |
| **tail** | - | - | - | - (hearts) | - (hearts) | huff (anger) |
| **back** | shrug | surprise | arch_stretch | arch_stretch, bashful (hearts) | bend_over* | huff |
| **neck** | step_back | shy | bashful | bashful (hearts) | neck_tilt* (hearts) | huff (anger) |
| **arms** | shrug | look_hand | shy | hand_over | hand_over, squirm | huff |

### Spanks

From **warm** up - **warm** (sleepy, happy, excited), **very warm** (snug,
affectionate, playful), or **lewd** whatever the warmth - a click on the avatar's bum is a **spank** instead of a
normal touch reaction:

- The avatar flinches (`spank_flinch`): hips jolt, back arches, shoulders snap
  up, a gasp and a blush, a tail flick. Every click, no cooldown.
- **The bum reddens**: a red glow over the cheeks, a big step redder
  each spank (deep red by the fourth), with a small flash on each one.
  It fades slowly, one spank's worth every **45 s**: four spanks stay
  red for a few minutes.
- **Playful, then cooling.** The first **3** spanks of a burst are play:
  they move nothing, and the first brings hearts (while lewd) or a sweat drop.
  From the **4th**, each one takes arousal **−0.15** (never below zero) and warmth **−0.05**
  off, the 4th shows an anger mark, and the touch-talk prompt says it's lowering
  the mood. Keep at it and arousal leaves the lewd bands, then warmth drops below
  warm, where the spanking stops. A burst ends after **30 s** without
  one.
- It's sent to the model like any touch ("with a spank on the butt, 5
  times") and may get a spoken line. A spank is never read as flirting
  (the spank count moves the mood itself); any other touch in the same
  moment still is.
- None of it while a tame stream is live, and in the other moods a click
  on the bum is an ordinary touch.

The numbers are `SPANK_FREE`, `SPANK_RESET`, `SPANK_DESIRE` and
`SPANK_WARMTH` in `mind/mood/exchange.py`, with `SPANK_FREE`,
`SPANK_RESET` and `SPANK_FORGET` (the fade) matching them in
`portrait/viewer/portrait.js`.

### Touch talk: a spoken line

The portrait reacts instantly. Separately, the touch is sent to the model and
the agent answers **out loud with one short line**, in character; the prompt has the
mood and what you were talking about:

- pokes within **1.5 s** are gathered into one ("on the head, 3 times");
- one line, at most **40 tokens**, no tools, no thinking;
- at most one every **12 s** (`portrait.touch_talk_cooldown`);
  touches in between get the portrait's reaction only;
- never while you're talking, while a reply is being generated or played, or while the agent has
  walked away;
- saved to the history as `*touches you on the head*` and the reply, so
  later turns have it and the mood reads it like any exchange.

`portrait.touch_talk false` (the settings pane's "touch talk") turns it
off.

## Every gesture

Generated from `portrait/gestures/`. 🔥 lewd (only while arousal is in a lewd band, never
on a tame stream) · 🔒 private (never from stream chat) · 🧍 full body only ·
💤 idle (plays on its own).

| Gesture | What it is (its `about` line) | Kind | Flags | Touch zones | Moods |
|---|---|---|---|---|---|
| `arch_stretch` | relaxed, unwinding, at ease: hands behind her head, arches her back with a long sigh | 5.0 s | 💤 | - | any |
| `bashful` | bashful, embarrassed, small and quiet: head tipped down, a hand at her collarbone, blushing | 5.5 s | - | - | any |
| `beckon_kiss` | flirty, teasing, wants you closer: beckons you over with a finger, winks, then blows you a kiss | chain: sultry_beckon → blow_kiss | 🔒 | mouth, chest | loving |
| `bend_forward` | bending forward at the waist toward you, looking up at you: a stretch, a closer look | 4.0 s | 🧍 | - | neutral, warm, loving |
| `bend_over` | lewd, teasing: bends right over with her back to you, hands on her backside | 9.0 s | 🔥🔒🧍 | butt, back | aroused |
| `blow_kiss` | fond, affectionate, sending love, goodnight: fingers to her lips, then blows you a kiss | 3.0 s | - | - | any |
| `boop` | booped on the nose: squeezes her eyes shut, 'hey!', then a happy flustered smile | 1.8 s | - | nose | neutral, warm, loving |
| `bounce` | happy, cheerful, can't keep it in: bounces happily on the spot | 1.3 s | 💤 | - | any |
| `climax` | lewd, heated: peaks, then left out of breath | chain: touch_self → pant | 🔥🔒 | groin | very aroused |
| `cry` | deeply sad, hurt, grieving, moved to tears: head down, shoulders shaking with sobs | 7.0 s | - | - | any |
| `cup_breasts` | lewd, teasing: hands flat on her chest, blushing and panting | 8.5 s | 🔥 | - | any |
| `dance` | celebrating, feeling great, music, playful: a cute dance to the beat | 16 s | - | - | any |
| `explain` | - | 2.4 s | - | - | any |
| `face_me` | turning back to face you, giving you her attention: the view swings back to her front | turn (0°) | - | - | any |
| `finger_fidget` | lost in thought, idly fidgeting: fiddling with her fingers in front of her, eyes drifting up | 3.2 s | 💤 | - | any |
| `finger_poke` | shy and sheepish: index fingertips poking together in front of her chest, eyes glancing up | 3.6 s | 💤 | - | any |
| `finger_lips` | flirty, teasing, a little heated: a fingertip drags her bottom lip down, then she bites it | 3.6 s | 💤 | mouth | slightly aroused, aroused |
| `giggle` | amused, tickled, a little embarrassed: covers her mouth and giggles, shoulders bobbing | 2.4 s | - | tummy | warm, loving, aroused |
| `glowstick_dance` | raving, hyped, music: dancing with glow sticks, pumping them overhead to the beat | 7.5 s | - | - | any |
| `hand_stroke` | lewd, playful and heated: her hand stroking in front of her hips, eyes on you | 6.0 s | 🔥🔒 | groin | aroused |
| `hands_on_chest` | - | 4.0 s | - | - | any |
| `huff` | annoyed, grumpy, offended: arms crossed tight, chin up, looks away with a huff | 3.0 s | - | head, tummy, arms | grudge |
| `hug` | affectionate, comforting, glad you're here, missing you: arms open, then wraps you in a hug, head on your shoulder | 4.6 s | - | - | any |
| `jog` | energetic, restless, exercise, can't sit still: runs on the spot, then catches her breath | 5.0 s | - | - | any |
| `jump` | big excitement, great news, thrilled: jumps for joy | 1.35 s | - | - | any |
| `knee_lift` | ticklish, startled by a touch: knee jerks up with a squeak and a laugh | 1.9 s | 🧍 | legs | neutral, warm |
| `lean_kiss` | tender, loving: cups your cheek and leans in to kiss you | 4.8 s | - | mouth | loving |
| `leg_hold` | lewd, smug, teasing: holds one leg straight up against her shoulder, arm hooked round it | 7.2 s | 🔥🔒🧍 | legs | aroused |
| `lip_bite` | a first flutter of interest, flustered and a little turned on: bites her lip and looks away | 2.6 s | - | neck, chest, tummy | slightly aroused |
| `look_around` | curious, taking in the room: glances to one side, then the other, then back | 5.0 s | 💤 | - | any |
| `look_back` | lewd, teasing: turns around, bends over and looks back at you over her shoulder | 7.0 s | 🔥🔒🧍 | - | any |
| `look_hand` | - | 3.6 s | 💤 | - | any |
| `masturbate` | lewd, heated: touches herself until she's spent, then out of breath | chain: touch_self → touch_self → pant | 🔥🔒 | groin | very aroused |
| `music_sway` | relaxed, enjoying a calm song: sways gently side to side to it | 5.3 s | 💤 | - | any |
| `nose_tease` | lewd, teasing: looks up at you, lips parted, blushing | 4.2 s | 🔥🔒 | nose | aroused |
| `open_wide` | lewd, teasing: blushing, eyes half closed, mouth opened wide and held | 4.0 s | 🔥🔒 | mouth | aroused |
| `pant` | out of breath, exhausted, worn out after effort: bent over, hands on her knees, then a long sigh | 7.5 s | - | - | any |
| `pat_hmph` | hmph: chin up, turns her head away from a pat she didn't want, a small pout | 2.6 s | - | head | cool, grudge |
| `pat_lean` | enjoying a head pat: tips her head up into your hand, eyes closed, content | 3.2 s | - | head | neutral, warm, loving |
| `pat_nuzzle` | nuzzling into a head pat like a cat, eyes closed, blushing and happy | 3.4 s | - | head | loving, aroused |
| `peace_dance` | cute, playful, showing off: a little dance with peace signs by her face and a wink | 16 s | - | - | any |
| `say_ah` | opens her mouth wide, 'aah', like at the dentist; playful, a bit silly | 2.8 s | - | mouth | neutral, warm, loving |
| `shh` | a secret, mischief, being sly: finger to her lips with a sly smile | 2.8 s | - | - | any |
| `shiver` | cold, chilly, freezing: shivering, shoulders up, teeth chattering | 3.2 s | - | - | any |
| `shrug` | unsure, don't know, oh well, whatever: a shrug with open hands | 2.2 s | - | - | any |
| `shy` | shy, flustered by a compliment, sweet on you: hands together at her chest, looks away shyly, then peeks back at you | 4.2 s | 🔒 | - | any |
| `spank_flinch` | flinching from a spank, surprised and flustered | 0.9 s | 🔥🔒 | (bum, warm and up - see Spanks) | warm, very warm, lewd |
| `standing_split` | bored, idly showing off: a standing split, leg held up by the ankle | 6.6 s | 🧍 | legs | neutral, calm, tired |
| `step_back` | annoyed, not having it, wants space: steps back away from you, chin up, looking off | 2.8 s | 🧍 | legs | cool |
| `stretch` | tired, sleepy, just woke up: arms up over her head in a big stretch and a yawn | 4.2 s | 💤 | - | any |
| `sulk` | - | 600 s | - | - | any |
| `sultry_beckon` | sultry, inviting, come here: curls her fingers to beckon you, other hand on her hip, a sly smile | 3.4 s | 🔒 | - | any |
| `surprise` | happily surprised, delighted by something unexpected: a little gasp, hands flying to her chest | 3.2 s | - | - | any |
| `touch_self` | lewd, heated: one hand on her breast, one between her legs, blushing and panting | 10 s | 🔥🔒 | - | any |
| `tuck_hair` | - | 2.6 s | 💤 | - | any |
| `turn_around` | turning around, showing you her back: the view swings round behind her | turn (180°) | - | - | any |
| `turn_side` | turning to the side, showing her profile: the view swings round to her side | turn (90°) | - | - | any |
| `wave` | hello, goodbye, see you, welcome back: a friendly wave | 2.6 s | - | - | any |
| `weight_shift` | pleased, coy, showing off a little: shifts her weight onto one hip, head tilted | 3.8 s | 🧍 | legs | warm, loving |
| `wink` | playful, teasing, a little flirty, in on the joke: winks at you with a smile | 1.6 s | - | - | any |

Two of them also play on their own at the right moment: `finger_fidget` now
and then while the model is generating, and `music_sway` on a calm song (an
energetic one gets a dance), at the song's tempo.

How replies set gestures off is `portrait.gestures`:

- **tags**: the model is offered a few `[name]` tags that fit the mood, and
  writes one where it fits. Keywords in the reply are the fallback.
- **meaning**: an embedding model compares the exchange with each
  gesture's `about` (turns are never picked this way).
- **keywords** (default): only words in the reply's `*actions*` and emoji.
- **off**.

**Chains** (`chain: [...]`) play gestures one after another as one;
their own flags, touches, moods, sound and emotes apply. **Clips**
(`.vrma` files in `portrait/animations/`) play like gestures; see
[Portrait](portrait.md).

## Turning the avatar round

`turn_around`, `turn_side` and `face_me` swing the camera round the avatar
instead of moving it. The view eases round in about a second and
drifts back to the front after **120 s**.

**Ask the way you'd say it.** What you type or say turns the avatar
straight away, before the reply (portrait/viewer/turns.js), even with
`portrait.gestures` off:

| You say | The avatar |
|---|---|
| turn around, spin around | turns round; again brings it back |
| show me your ass / bum / butt / back, let me see your behind | shows you its back |
| turn to the side, turn sideways, show me your profile | shows you its side |
| turn left, turn right | turns a quarter that way, from wherever it is |
| turn 90, turn 180 deg, turn -45 | turns that far (+ is its right) |
| face me, turn back, turn to me | faces you again |

"Turn left", "turn around", "turn back" and the numbers count only in a
short message (8 words or fewer), so "I had to turn left at the lights"
doesn't spin it. **The reply can do it too:** `*turns around*`,
`*spins around*`, `*turns sideways*`, `*turns back to you*` in the reply.
When you've just asked, a `*turns around*` in the answer doesn't
turn it back again. Chat has `!turn`, `!side` and `!front`. Your mouse can't
rotate the live portrait - only the reply and chat can.

## The avatar's clothes

On a human model whose clothes are separate pieces (a VRoid export keeps
them that way), the clothes can come off and go back on, piece by piece:
*top*, *tie*, *bottoms* and so on, down to the underwear. Taking a piece
off hides it; nothing reloads. The robot has nothing that comes off. See
*Clothes* in [Portrait](portrait.md) for the pose studio's tab.

A VRoid export works as it is: its clothes are found by VRoid's own material
names. Any other VRM model works with a file next to it naming its pieces,
`<model>.outfits.json`, by part of each material's name:

```json
{"pieces": {"Jacket": "top", "Skirt": "bottoms", "Bra": "bra", "Panties": "panties"}}
```

The usual labels are top, tie, bottoms, shoes and socks, and for underwear bra, panties,
boxers, briefs and undershirt. For underwear with another label, list it:
`"underwear": ["loincloth"]`. Each name is
a whole word of the material's name, capitals as they are ("Bra" is in
"Underwear_Bra", not in "Hair_Braid"). A material named there is clothing
whatever it's called; anything not named stays on.
The same file fixes a VRoid piece the code guessed wrong.

In a conversation it's the model's own choice: it calls its `change_outfit` tool, or
doesn't, so it can say no. `portrait.clothes` on the settings page can let plain words count
as well ([below](#how-the-conversation-changes-them)).

**Underwear that comes off** needs a model where the bra and panties are
pieces of their own. VRoid paints underwear onto the skin, so a plain VRoid
export never has that: on one, "strip" stops at the underwear, and a
topless model is a switch you make yourself (`/portrait use`). Luna's
`models/luna/human.vrm` is built for it: a VRoid export with bare skin
under the clothes, plus the bra and panties as their own meshes (cut from
the body where the underwear layers from `portrait/source/layers/` are
painted, a hair off the skin, on the same bones), named in
`human.outfits.json`. `human_nsfw.vrm` stays as the fully bare model you
switch to yourself. On it, "strip" still means down to the
underwear, and "get naked" (`/outfit bare`, a `*gets naked*` in the reply) is
everything, with the same rules as any piece below.

Underwear under clothes is hidden while they're on, since it sits a hair off
the skin and would poke through the shorts. It shows the moment the top or
bottoms come off, and it still counts as worn (the prompt still has which set
is on). What covers what is `covers` in the model's `outfits.json`,
by label. When the file doesn't say, the top covers a bra or undershirt, and the
bottoms cover panties, boxers or briefs. A model with a skirt you can see up would use
`"covers": {"top":
["bra"]}`, and `"covers": {}` turns it off.

Pieces listed in `keep` stay on through "strip to underwear" and "get
naked", and only come off when asked for by name ("take your socks off",
`/outfit off socks`). They don't count toward dressed or bare either. Sora
keeps her socks (`"keep": ["socks"]`): the feet under them aren't finished.

**Underwear sets** are the same bra and panties in other pictures. The default
white set is built into `human.vrm` (Dot's white rose, from
`portrait/source/templates/dot/white-rose-*.png`, put in with
`portrait/source/fixes/swap_default_set.py`); the others (midnight sparkle, sakura
pinstripe, mint microdot, lavender rib, cream cotton, espresso, cherry and ocean, named
midnight, sakura, mint, lavender, cream, espresso, cherry and ocean) are pictures in `models/luna/sets/`,
listed in `human.outfits.json`. They're copies of the ones in
`portrait/source/templates/dot/` (the bras from its `*-bra-logo-centered.png`
files). They follow VRoid's own bra outline, which
reaches past the edge of `human.vrm`'s bra mesh at the outer top of each cup,
so the bra mesh there was extended to match (made in Blender, following the
skin 1.5 mm out with the skin's own weights, and put into the model with
`portrait/source/fixes/splice_bra.py`, which changes nothing else in it):

```json
"default_name": "white",
"sets": {"mint": {"bra": "sets/mint-bra.png", "panties": "sets/mint-panties.png"}}
```

Each picture is laid out like the model's own texture for that piece (same
size, same UV), keyed by the piece's label. Switching only changes the
picture: what's on or off stays as it was. Pick one in the pose studio's
Clothes tab (**underwear set**), or `/outfit set mint` (`/outfit set` lists
them). Or just ask: "put on the blue set" goes through
the `change_outfit` tool, which only knows the sets the model really has, says
so when there's no such set, and changes nothing in tame mode. The portrait
stores it per model.

**Everything on is one set.** Naming a set changes all of it: the bra and panties, the
nightgown, and the socks in the sets that have a picture for them. Matching isn't left to the
model. A single piece goes in a set of its own only when your message names that set, or
a plain colour it was found for ("put on the red bra"): the rest stays as it is. Any model can have sets
this way, and Cards carry them ([Cards](cards.md)). The model can also pick one in free
time ([Learning](learning.md#free-time-what-the-model-picks)), and the
situation line always says which set is on ("Wearing: your clothes
(underwear: the mint set)"), so the agent can answer if you ask. In tame mode
it's left out while the avatar is fully dressed, so it isn't there to bring up on
stream.

**Outfits** are whole changes of clothes in the same model: the everyday
clothes, and a **nightgown** on both human models (`human.vrm` and `sora.vrm`).
The nightgown is a sheer slip over the underwear, in the same set as the underwear (each set in `outfits.json` has a `nightgown` picture next to its bra and panties, and the default white set's is in the model), with its own spring
bones so the skirt sways and swings when the avatar moves (colliders on the
thighs, calves and hips keep it off the legs). Only the outfit being worn
counts: changing into the nightgown takes the everyday clothes off and puts the
nightgown and underwear on, pieces put back on are that outfit's (`/outfit dressed`
dresses it in the outfit it's in), "get dressed" from you puts the everyday clothes
back on, and the underwear sets work the same under either. `outfits.json` names them by
label; every other piece that isn't underwear or kept is the everyday outfit
(`default_outfit`, "clothes" if it isn't set):

```json
"pieces": {"Nightgown": "nightgown"},
"default_outfit": "clothes",
"outfits": {"nightgown": {"pieces": ["nightgown"], "tame": false}}
```

`"tame": false` keeps an outfit off a stream with lewd off: tame mode puts the
everyday clothes back on, and nothing changes into it while tame mode is on.
Change outfits in the pose studio's Clothes tab (**outfit**), the debug panel,
`/outfit wear nightgown` (`/outfit wear clothes` to change back), or just ask:
"put on your nightgown" goes through `change_outfit`, which changes on screen
(turned away, the same move as a set change), and "get dressed" puts the
everyday clothes back on. The situation line says "Wearing: your nightgown"
while it's on. In free time the model decides what to wear itself: any outfit, any
pieces, all of it or none, in any set. On a stream it's the everyday clothes
([Learning](learning.md#free-time-what-the-model-picks)). The Blender file it was made in is
`portrait/source/assets/Nightgown/nightgown.blend`.

### Pronouns and words for clothes

The avatar doesn't have to be a she. Its pronouns come from the first of these
that has them:

1. `"pronouns"` in `agent/agent.json`
2. `"pronouns"` in the model's own `<model>.outfits.json`
3. she/her

They decide which words mean which piece of clothing, and whose clothes an action
in the reply is about: on a he/him avatar with `portrait.clothes` at `both`,
`*takes off his jacket*` is the avatar's own jacket. Only the ones in `agent.json`
are also put in the prompt, so for a persona that isn't a she, set them there.

**The words** are in `portrait/clothes.json`, with a list for each pronoun: for each
piece, what people call it (a top is also a shirt, blouse or hoodie), then the words
for the whole outfit and for all of the underwear. The avatar's own list is read
first and the others stand behind it, so "briefs" are boxers on him and panties on
her, and a skirt on him is still a skirt. Pronouns with no list use they/them, or
you can add a list of your own (`"xe/xem"`). Edits count from the next message.

**What one model's own piece is called** goes in its `outfits.json`:

```json
"pronouns": "she/her",
"called": {"top": ["dress", "sundress"]}
```

The first is the name it goes by, the others mean it too. Sora's dress is the
piece `top`, so this is what makes "take off your dress" work.

### How the conversation changes them

| How | Example |
|---|---|
| The model chooses | You ask, and it calls `change_outfit`: a piece, several, a set, an outfit, "dressed", "everything but the bra". It can do all of what you asked, part of it, or say no. Writing `*slips her top off*` without calling it changes nothing |
| Your plain words (`both`) | take off your top, lose the tie, take off your shoes and socks, strip, get dressed, put your shirt back on; on a model with underwear pieces also take off your bra, your panties, your underwear (both), get naked; by name, an outfit or set: put on your nightgown (or nightie), wear the ocean set, change into your cherry underwear, take off your nightgown. They count as soon as you send them, before there's a reply to say no in; any piece is found by the label `outfits.json` gives it |
| Actions in the reply (`both`) | `*slips her top off*`, `*kicks off her shoes*`, `*pulls her shirt back on*`, `*gets dressed*`, `*slips out of her panties*`, `*gets naked*` in the reply, or in the first person the way roleplay replies are written: `*unhooks my bra*`, `*slips out of my shorts*`, `*pulls my panties back into place*` |
| A tag from the model (`tags`) | `[top_off]`, `[undress]`, `[top_on]`, `[dress]`, `[bra_off]` |
| `/outfit` | `/outfit underwear`, `/outfit bare`, `/outfit dressed`, `/outfit off tie`, `/outfit on top`, `/outfit set mint`, `/outfit wear nightgown`; on its own it says what the avatar is wearing |
| `/blanket` | `/blanket on`, `/blanket off`, or `/blanket` to swap: a plaid blanket round the shoulders that moves with the avatar |

Which of these count is `portrait.clothes`, set with
`/portrait clothes <mode>` or the **clothes** row in the settings pane:

- **model** (default): `change_outfit` alone. The model calls it or it doesn't.
- **both**: that, and plain words: yours, and the actions written in the reply. They go
  through the same code as the tool, so the two never disagree about what's on. Once
  the tool has made a change in a turn, the reply's actions are only telling it, and aren't
  acted on again.
- **tags**: `change_outfit`, and tags the model can write. The clothes tags that fit what's on now (at
  most four: `[undress]` and a `_off` for each piece being worn,
  `[dress]` and an `_on` for each piece that's off) go in the same prompt
  line as the gesture tags, and are cut from the reply. Taking
  things off is only offered in your own turns, never on a tame stream,
  and only while arousal is aroused and up (the same rule as the lewd
  gestures; with mood switched off, always). Otherwise a small model can read the list as
  something to do. Asking still works in any mood, and a tag the model writes
  anyway still plays.
- **gestures**: follows your gesture setting. Tags gives tags, off gives off, meaning and
  keywords give model.
- **off**: nothing from the conversation. `/outfit` and the pose studio
  still work.

Putting clothes on always works. Taking them off doesn't happen:

- in tame mode (and turning tame mode on dresses the avatar),
- for stream chat, or a guest at the keyboard,
- in `both`, on your word alone while warmth is cool, a grudge is running or the agent has
  walked off. Then it's up to the model.

A model that only describes a change hasn't made one. When its thinking had decided to call
`change_outfit` and it only wrote about it, it's
[sent back](reasoning.md#adaptive-thinking-llama-server) to really do it, as with any other tool, and the new reply takes the
first one's place. If it decided against changing, or never thought of the tool, nothing pushes it.
A thumbs down on that last kind is what a [patch](patches.md) learns from.

**Pieces are taken off, not just vanished.** Each piece that comes off
plays the gesture that takes it off, and the piece goes at the right moment
in it: `tie_off` (loosens the knot, lifts it over the head), `top_off`
(pulls it up over the head; the tie goes with it, since it sits on the
collar) and `bottoms_off` (pushes the shorts or skirt down and steps out),
and on a model with underwear pieces `bra_off` (unhooks it behind the back,
holds it to the chest, then draws it away with the other arm still across
the chest) and `panties_off` (the same moves as `bottoms_off`).
"Strip" plays them one after another. A piece without a gesture just goes,
and so does one while the hands are busy (the mug). "Get dressed" or "put
your top back on" partway through stops the rest, and the arms come down;
so does tame mode coming on. While one plays, a giggle or a wave from the
reply doesn't pull the arms away. These are rough
first passes, to refine in the pose studio; any gesture can take a piece
off with `clothes: [{ at: 2.0, off: ['top'] }]`, and the studio's Details
tab sets it (**+ clothes**: the piece, off or on, and when).

"Don't take your top off", "keep your shirt on" and a `*starts to take off
her top*` or `*teases at the hem*` in the reply change nothing. What's on is kept
in the browser per model, so a reload doesn't dress the avatar again, and Luna
is told after every change: with `situation.clothes` on, a line in the
situation block says what's off, so the model doesn't offer to take off a top
that isn't on. Fully dressed says nothing, and neither does a closed
portrait. A model with two pieces of the same kind ("top 1", "top 2")
takes both off for "take off your top".

## Sounds and pronunciation

**Sounds.** Put clips in `portrait/sounds/` (mp3, ogg, wav, m4a). The clips
there go in git; keep full recordings in `portrait/sounds/source/`, which
git ignores. A gesture names one:

```js
sound: 'touch-self'                                  // the file touch-self.mp3
sound: { name: 'moan', from: 'random', len: 11 },    // a random stretch, 11 s
```

- A **folder** (`gasp/`) or **numbered files** (`moan01.mp3`,
  `moan02.mp3`) answer to one name and one is picked at random.
- `from` is seconds into the clip or `random`; `len` defaults to the
  gesture's length. It fades out at the end, or when another gesture
  starts.
- No file, no sound: nothing breaks.
- `/portrait sounds off` turns them off, `/portrait sounds on` back on, and
  `/portrait sounds 50%` sets the volume. The same switches are
  `portrait.sounds` and `portrait.sound_volume` (0-1, default 0.8) in the
  settings page. An open portrait follows straight away; a clip that's
  playing fades out.
- Keep a `CREDITS.md` there for packs that ask for credit.

**Pronunciation.** Kokoro spells out words it doesn't know ("N-Y-A").
`pronounce` in agent.json fixes that for the voice only:

```json
"pronounce": { "nya": "/njˈɑ/", "nyan": "/njˈɑn/", "mew": "/mjˈu/", "meow": "/miˈW/", "mrrp": "/mˈɜɹp/" }
```

Any case, and a stretched last letter counts ("Nyaaa"). Real words that
merely contain one ("Kenya") are left alone. The phonemes use Kokoro's
own symbols (`W` is the "ow" sound, `ˈ` marks the stressed part).

## Stream chat

Viewers don't move the mood dials (only how busy the room is counts,
as company), but they can make the avatar move:

| Command | What the avatar does |
|---|---|
| `!wave` `!hi` `!hello` | waves |
| `!hug` | hugs |
| `!jump` | jumps |
| `!bounce` `!hop` | bounces |
| `!dance` | dances |
| `!jog` `!run` | jogs |
| `!shrug` | shrugs |
| `!stretch` | stretches |
| `!kiss` `!blowkiss` | blows a kiss |
| `!bashful` `!blush` | goes bashful |
| `!turn` | turns round (again to come back) |
| `!side` | side view |
| `!front` | faces the front |

One command every 5 s across the whole chat. Plain chat works too: a
hug for the agent, someone new saying hi, bye, laughing or hype can get a
wave, a hug, a jump or a bounce. **Private** gestures never play from
chat; **lewd** ones never play on a tame stream. See [Stream
chat](chat.md).

## Making your own: the pose studio

The debug viewer (`./studio.sh`, or `?debug=1`) has a **pose studio**
window: pose the avatar with sliders (click a part of it to pick the bone),
lay keyframes on a timeline, set every detail on this page (touches,
moods, flags, sound, emotes, tail), link gestures into chains, and
**save** straight into `portrait/gestures/`. It plays through the same
engine as everything else, so what you see is what plays. Details in
[Portrait](portrait.md#the-pose-studio-making-gestures-without-code).

## Settings reference

```json
"mood": {
    "enabled": true, "intensity": 1, "warmth": 0.2, "recovery": 0.25,
    "prompt": true, "voice": true, "face": true, "gestures": true,
    "emotes": true, "affection": true,
    "walk_away": true, "walk_away_after": 3, "walk_away_minutes": 10
},
"portrait": {
    "gestures": "keywords", "chat_gestures": true, "touch_talk": true,
    "touch_talk_cooldown": 12, "sounds": true, "sound_volume": 0.8
},
"twitch":  { "lewd": false },
"youtube": { "lewd": false }
```

| Setting | Default | What it does |
|---|---|---|
| `mood.enabled` | true | The whole mood system |
| `mood.intensity` | 1 | 0 almost flat (rests calm, nothing moves it), 1 as designed, 2 very visibly emotional |
| `mood.warmth` | 0.2 | Where warmth rests (the calm row; 0.35 and up is the happy row) |
| `mood.recovery` | 0.25 | How hard each turn pulls the values home (0 = moods never fade, 1 = nothing lasts a turn) |
| `mood.hurt` | 2 | How hard an insult lands, 0 to 4. 1 is the old gentle slide; at 2 the second insult starts a grudge |
| `mood.forgive` | 0.5 | How fast warmth climbs back up from below its resting value, 0.05 to 1. 1 is the old quick bounce back |
| `mood.settle_minutes` | 45 | Minutes for half of any extra warmth or energy to wear off on its own, idle or not |
| `mood.arousal_minutes` | 15 | Minutes for half of the arousal to wear off once the scene has moved on |
| `mood.put_off_minutes` | 3 | Minutes for half of being put off to wear off |
| `mood.prompt` | true | The mood line in the system prompt |
| `mood.voice` | true | The speed and pitch tint |
| `mood.face` | true | The avatar's face and quick feelings on the portrait |
| `mood.gestures` | true | Mood idle moves and feeling gestures |
| `mood.emotes` | true | Hearts, sweat, anger, question |
| `mood.affection` | true | The exchange reading (and so arousal, grudge, walk-away) |
| `mood.walk_away` | true | Walking away after repeated hostility |
| `mood.walk_away_after` | 3 | Hostile exchanges in a row |
| `mood.walk_away_minutes` | 10 | How long a walk-away lasts |
| `portrait.gestures` | keywords | tags / meaning / keywords / off |
| `portrait.clothes` | model | model (its own choice) / both (plain words too) / tags / gestures (follow the row above) / off |
| `portrait.chat_gestures` | true | Viewers' commands and chat reactions |
| `portrait.touch_talk` | true | The spoken line when the avatar is touched |
| `portrait.touch_talk_cooldown` | 12 | Seconds between spoken touch lines |
| `portrait.sounds` | true | Gesture sounds |
| `portrait.sound_volume` | 0.8 | 0-1 |
| `twitch.lewd`, `youtube.lewd` | false | Show arousal while that stream is live |

In `agent/moods.json`: `arousal` (edges, words, lines, faces, voices, emotes, idles, lewd), `grudge.minutes` (20),
`compliment.rating` (3), and every mood and feeling. In `mind/mood/exchange.py`: the
arousal and hostility weights (`AROUSAL_FLIRT`, `AROUSAL_AFFECTION`,
`OFF_PUTTING`, `HOSTILE_PUT_OFF`, `PUT_OFF_EASE`, `PUT_OFF_KIND`,
`INTIMATE_HOLD`, `SCENE_MOVED`, `HOSTILE_HIT`).

## Recipes

**Steadier, for work.** `mood.intensity` 0.3, `mood.face` and
`mood.gestures` false, `mood.walk_away` false. Same engine, much less
swing.

**More emotional.** `mood.intensity` 1.5-2. Faces, swings and
voice tint all scale up.

**Change what a mood is.** Edit its entry in `agent/moods.json` -
lines, face, voice, idle, emote. Picked up on the next turn; a typo
keeps the last good version and `/mood` says what's wrong.

**Add a quick feeling.** Add it to `feelings` with a face, an optional
gesture and emote, and a nudge. The model is offered it next turn.

**Change a touch reaction.** Edit the zone and mood in
`portrait/touch.json` (gestures, face, seconds, emote, ears). Or have a
gesture tag itself in with `touch:` and `moods:`.

**Make a new gesture and tie it to a touch.** Pose studio → animate it →
details: tick the zone and the moods → save. It joins that touch in
those moods at once.

**Make lewd harder or impossible.** In `agent/moods.json` `arousal`, raise
the edges (it takes longer to get there), or move `"lewd": true` to only
`very aroused`, or remove it (never). Or keep it but hide it on stream
with the `twitch` / `youtube` `lewd` settings.

**Longer grudges.** Raise `grudge.minutes`.

## When something's off

| Problem | Look at |
|---|---|
| The mood never changes | `/mood` shows both dials, the band each is in, what your last message scored and what moved them. Is `mood.enabled` on? Is `mood.affection` on (without it only the free signals move it)? |
| Arousal never builds | `/mood` shows arousal on a bar and what your last message scored (field 5 needs to be 1 or 2). Below zero, it has to wear off first. Cool warmth shows it as neither. Is a tame stream live? |
| Stuck sulky | A grudge: `/mood` shows the minutes left. Apologise, or `/mood reset` |
| No replies | A walk-away. Make up, wait 10 minutes, or `/mood reset` |
| A touch does nothing | That zone has no entry for the current mood (hover in the debug viewer shows it), or the cooldown, or a full-body gesture in bust framing |
| A gesture never plays | 🧍 needs full-body framing; 🔒 never from chat; 🔥 not on a tame stream. The control panel's red text lists files that didn't load |
| A sound doesn't play | Is the file in `portrait/sounds/` with the name the gesture uses? A browser may want one click on the page before it plays audio |
| The voice says "N-Y-A" | Add the word to `pronounce` in agent.json |
