# Portrait

<img width="1210" alt="Luna's portrait window next to the terminal" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/portrait.png" />

```
/portrait          the animated portrait in a small window of its own (again closes it)
/portrait obs      the see-through URL for an OBS browser source
```

A window with the avatar in it that follows what the agent is doing. The avatar blinks and
glances around, looks up and to the side while the model generates, and looks at
you while you talk. Its ears twitch now and then and perk up when you
start speaking. Its mouth moves with the actual voice: every sentence's
loudness is sent to the page as it starts playing. The mood shows as a
smile, a blush or a frown. A failed tool gets a moment of spiral eyes,
and a big jump in warmth gets a flustered ><.

It's served by the live monitor, so `monitor.enabled` has to be on.
`/portrait` opens it in a window of its own with no address bar or tabs,
in its own process so `/portrait` can close it again:

1. A Chromium-style browser's app window (Chromium, Chrome, Brave, Edge,
   Vivaldi), on the PATH or installed as a Flatpak.
2. Otherwise Firefox (also as a Flatpak), on a profile of its own
   (`~/.cache/luna-portrait-firefox`) whose `userChrome.css` hides every
   toolbar. Firefox has no app mode, so this is the nearest thing.
3. Otherwise your normal browser, as a tab.

`portrait.browser` sets the command yourself (`{url}`, `{w}`, `{h}` are
filled in). Whatever opens it, the browser's own messages go nowhere, so
they can't print over Luna's screen. On Hyprland, float and pin it by
title (Firefox adds its name to the title):

```
windowrulev2 = float, title:^Luna( . Mozilla Firefox)?$
windowrulev2 = pin, title:^Luna( . Mozilla Firefox)?$
```

**The avatar looks at the conversation.** On Hyprland the live monitor checks
twice a second where the portrait window and Luna's terminal are, and
tells the page. The avatar turns its head and eyes towards the terminal while
you talk and while a reply plays, and drifts back to it when idle. Move
either window and the gaze follows. Anywhere that can't be worked out (another
compositor, OBS, the terminal on another workspace) it looks straight
ahead as before. If a model was rigged mirrored and looks the wrong way,
set `"flip_gaze": true` in `portrait.live2d`.

**Generation is something you can watch.** While the model is generating, the avatar looks up and away from
you, to the side, then down for a moment as if weighing it, switches
sides, and glances back at you now and then. Its eyes dart in small
movements, its head follows further and wanders on its own, tilts
towards the side it's looking, and its brow lifts a little. It's the
same for the Live2D and the 3D portrait (`portrait/viewer/look.js`).

**Framing**: how much of the avatar shows, *bust* (head and shoulders, the
default) or *full* (the whole body). Switch it on the **frame** row in the
settings pane's Portrait section (Tab three times); an open portrait reframes straight away,
and it's saved as `portrait.frame` in config.json. It's set in metres on the model, not in pixels, so a 1080p,
1440p or 4K screen of the same shape shows the same amount of the avatar, only
sharper. A tall, narrow window (a monitor in portrait) shows more of it
than a wide one.

Page options: `?bg=transparent` (OBS), `?frame=face` (closer crop),
`?frame=full` (the whole body); a page with `?frame` on its URL keeps that
framing and ignores the setting and the toggle, so an OBS source can
keep its own,
`?debug=1` (test buttons for every reaction, including *you: left /
right / ahead* to try the looking), `?demo=1` (acts out a conversation
on its own), `?fan=1` (for an HDMI hologram fan: black, the whole body,
nothing else). Hologram fans, HDMI and WiFi: [fans.md](fans.md).

## Behind the avatar

<img width="1210" alt="Luna in the terminal beside the portrait, with an autumn room picked by the seasonal background" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/portrait-seasonal.jpg" />

`/settings`, Portrait, **background**, picks what's behind the avatar and changes an
open portrait straight away:

- **default**: the usual dark gradient.
- **none**: see-through.
- **a colour**: pick one with the swatch.
- **a picture**: any `.png`, `.jpg` or `.webp` you put in
  `portrait/backgrounds/`. It fills the window and is cropped to fit.
- **seasonal**: a picture from `portrait/backgrounds/seasonal/` picked by the
  date and the time of day, changing on its own with a slow fade. A holiday
  wins on its days (Halloween Oct 24-31, Christmas Dec 15-26, New Year's Eve
  and Day, Valentine's Feb 13-14), otherwise the season; `-night` pictures
  take over after dark (sunrise and sunset are set for about 52°N, so a bit
  early or late far from there). South of the equator the seasons flip; the
  page guesses which side you're on from your time zone. Missing pictures fall back: night to day, a
  holiday to its season, nothing to the gradient. The folder's README lists
  the names. The control panel's background menu previews any of them, and
  `&bgdate=2026-12-24T21:00` on the address shows what a date would pick.

It's `portrait.background` in config.json (`""`, `"none"`, `"seasonal"`,
`"#1a1025"` or a file name). Apart from seasonal, it only ever changes when
you change it. The OBS page
(`?bg=transparent`) stays see-through and the hologram fans stay black
whatever it's set to.

**Light from the room.** The avatar's lights take on the colours of the picture (or
colour) behind it: candlelight makes it warmer, a cold blue room cooler. The
picture is read once when it changes, at a tiny size: its overall colour lights
it from above, the floor's from below, and its brightest spots (a lamp, a
window, candles) become its key and rim light. It costs nothing while it runs.
`portrait.match_light` sets how much, from 0 (the default white and pink light) to 1
(the room's); 0.6 by default. The control panel's **light from the room** slider
previews it, and `?matchlight=0` on the address turns it off for that page. The
gradient, see-through and the fans keep the default light.

### The 3D room

`/settings`, Portrait, **scene**: `2d` (the default) puts a 3D (VRM) avatar in front
of the background above; `3d` stands it in a furnished bedroom instead, always at full
body, and the frame, background and room-light settings rest until it's back on 2d. It switches an open portrait straight
away (the room takes a second or two to load the first time). Live2D models and
line faces are always 2d, and the OBS page, the hologram and the fans show the
avatar alone.

The room is `portrait/room/room.glb`, made in Blender from `portrait/room/room.blend`.
The avatar stands on its `spot_stand` node. When the camera is outside the room (full
body from far back, or turned to look at her from behind), the wall in the way is left
out, like a cutaway.

**Light and shadow.** The room and the avatar are lit separately: the room by the light
it was made under, the avatar by a dimmer, warmer light that comes from the lamp's side,
with a faint cool light from the window. (The room's materials and the avatar's toon
material answer light very differently, so one set of lights made the avatar glow.) The
avatar also casts a soft shadow on the floor just in front of its feet, so it stands in
the room instead of in front of it. `/settings`, Portrait: **room_shadow** turns the
shadow off and on, and **room_shadow_darkness** sets how dark it is (0 to 1, 0.35 by
default). Both change an open portrait straight away. The shadow costs one extra quick
pass over the avatar each frame, and nothing at all when it's off or outside the room.

**Looking around.** Drag (mouse or finger) to turn the view a little either way and up or
down; the wheel or a two-finger pinch comes closer, up to about a bust shot of her face. A
double-click or double-tap goes back to the usual view, and so does a minute of leaving it
alone. A quick click or tap on her is still a touch; a drag never is. It works the same in
the Android app's portrait, with nothing to update in the app.

Two things in the room change on their own:

- **the window** shows a picture from `portrait/room/textures/window/` by the date and
  the time of day, named like the seasonal backgrounds (`spring_day.png`,
  `winter_night.png`, `autumn_*` counts as fall). With none that fits it keeps the
  night view baked into the room. `&bgdate=2026-07-01T14:00` previews a date.
- **the picture on the wall** is one from `portrait/room/img/`, stretched to the
  frame. With more than one it moves to the next every 15 minutes.
- **decorations** for the holidays, from `portrait/room/seasonal/`: `christmas.glb`
  (Dec 15-26), `halloween.glb` (Oct 24-31), `valentines.glb` (Feb 13-14) and
  `newyear.glb` (Dec 31-Jan 1), on the same days as the seasonal backgrounds. A
  `winter.glb`, `fall.glb` and so on would show for the whole season. On other days
  the room is plain. `&bgdate=2026-10-31` previews them.

To change the room itself, open `room.blend`. Its `apply_textures` script (in
Blender's Text Editor) links the textures in `portrait/room/textures/` and exports
`room.glb` again, along with each set in its `Decor` collection to `seasonal/<name>.glb`; `TEXTURES.md` there lists what each texture is for. `?scene=3d` or
`?scene=2d` on the portrait's address overrides the setting for that page.

## Touch

Click a part of the avatar and it reacts (3D models). The cursor turns into a
pointing hand over anywhere that does something.

| Zone | Where |
|------|-------|
| head | the top and sides of the head, the hair, the ears: a head pat |
| nose | the middle of the face, between the eyes and the mouth |
| mouth | the mouth and chin |
| chest | from the collarbone down to the ribs |
| tummy | below the ribs to the hips |
| groin | between the hips and the top of the legs |
| legs | the rest of the legs (full-body framing); the leg gestures below |
| neck | the throat and the sides of the neck |
| arms | anywhere on the arms |
| back | the back of the torso |
| butt | the back of the hips (reachable when the avatar is turned, or from behind in full-body framing) |
| tail | the tail, on models whose tail has bones named "tail"; a model without one never gets it |

How it finds the spot: a ray goes from the camera through the cursor and
stops at the first piece of the avatar it meets. Each spot on the skin is
weighted to the bones it moves with, and the bone it follows most says
which part of the body that is: a hair strand counts as the head, the tail as
the tail. Front and back are measured in the avatar's own frame, so they hold with
it turned. A rigid accessory without skin weights uses the nearest bone. So the zones go wherever the avatar goes (leaning, jumping,
in the middle of a gesture), at any framing and any screen size, and a
part that's out of frame can't be touched (no legs in the bust view).

What plays is set in `portrait/touch.json`: for each zone, a reaction per
mood band, picked by the warmth value, and an aroused pool that takes
over while arousal is in the aroused band, whatever the mood. [touch-map.html](touch-map.html)
shows it all on one page (open it in a browser, or see it on the
[website](https://luna.imbored.me/info/touch-map)): the zones on a figure,
a table of every zone by mood, the aroused pool on its own, and the idle
and offered moves. After changing touches or gestures, refresh it with
`python portrait/source/touch_map_data.py docs/touch-map.html`.

<img width="1200" alt="The touch map: a plain figure, front and back, with its touch zones and labels, beside the steps a touch goes through, and the zone by mood table underneath" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/touch-map.png" />

- `cool` (warmth below -0.2), `neutral`, `warm` (above 0.35), `loving`
  (above 0.66), the same edges as `agent/moods.json`.
- `grudge`, while a grudge is running. A zone without it falls back to `cool`.
- Arousal's bands, `slightly aroused`, `aroused`, `very aroused` and
  the put off ones ([Moods](moods.md#arousal)). Each also answers for
  the stronger bands on its side, so an `aroused` reaction covers very
  aroused too. While arousal is in those bands they come first.
- A zone can also name one of the moods (`"playful": {...}`, `"mad"`),
  and that wins over its band.
- The order a touch looks in is the mood's tags, most specific first:
  arousal (very aroused, aroused, slightly aroused), the mood by name,
  grudge, then the warmth band. The debug viewer's hover shows which one
  answered.
- A reaction has `gestures` (one picked at random, any gesture from
  `portrait/gestures/`), `face` (a quick expression for a few seconds:
  `happy`, `relaxed`, `sad`, `angry`, `surprised`, `blush`, `lids`, 0 to
  1), `seconds` (how long that face holds, default 3.5), `emote`
  (`hearts`, `sweat`, `anger`, `question`; at most one every 30
  seconds, so they stay special) and `ears` (true twitches them).
- Leave a zone or a band out and that touch does nothing.

Gesture files can join in on their own, with no edit to touch.json. Two
lines in the gesture say which touches it answers:

```js
touch: ['legs'],             // the zones
moods: ['warm', 'loving'],   // bands, grudge, arousal words or mood names; leave it out for any mood
```

Those gestures are added to whatever the zone already lists, and one is
picked at random. They join for the tag the zone answers from: very
aroused, a chest touch answers from `aroused`, so a gesture tagged
`loving` stays out even though the mood may be loving too. Gestures marked
`lewd: true` only join while arousal is in a lewd band. A zone
with no entry for the current mood answers from the most specific mood a tagged
gesture has. A gesture with a left-handed copy (`left: true`) plays
on the side you touched. The leg gestures work this way:

| Gesture | What it does | Moods |
|---------|---------------|-------|
| `knee_lift` | ticklish: the knee you touched jerks up, the avatar leans over it laughing | neutral, warm |
| `weight_shift` | pleased and posey: hips sway over, one knee bends in, head tilted | warm, loving |
| `step_back` | "hey": a step back, leaning away, chin up | cool |

They have an `about` line too, so in tags mode the model can use them in
conversation like any other gesture, but only while the portrait is framed full
body (`full: true` in the file): in the bust view the legs are out of
shot, so they aren't offered and cost no prompt tokens.

**Touches add up.** A reaction can take a few touches to get going:
`build` is how many touches on that part it takes before the full
reaction plays, and `soft` is what plays until then. Both can be one
value or one per energy (`tired`, `even`, `wired`, the energy dial with the
same edges as moods.json). The soft gesture plays on the first touch only;
after that it's just the face, so not every touch is a big move. A part of
the body that's had its full reaction, or hasn't been touched for
`build_seconds` (15), starts over. The `aroused` reactions use it on the
chest, tummy, groin, back and legs:

```json
"build": { "tired": 3, "even": 2, "wired": 1 },
"soft": {
    "tired": { "gestures": ["sleepy_lean"], "face": { "relaxed": 0.6, "blush": 0.5, "lids": 0.5 } },
    "even": { "gestures": ["squirm"], "face": { "blush": 0.7, "happy": 0.2, "lids": 0.4 } }
}
```

So at tired energy, the avatar settles into it first (`sleepy_lean`, or `hand_over` on
the chest: its hand over yours), and only the third touch gets the full
reaction; even, the second; wired, every touch. A reaction without `build` answers every touch. The
debug viewer's hover shows how far along a part is (`2/3 (tired)`).
With touch talk on, the line's prompt has the energy band too.

`cooldown` is the seconds between reactions. Keep poking (`too_much`:
5 touches in 8 seconds) and `too_much_reaction` plays instead. The
file is read when the portrait opens, so reload it after an edit;
`"enabled": false` turns touching off.

**The agent answers, too.** With **touch talk** on (the settings pane's Portrait
section, or `portrait.touch_talk` in config.json; on by default), Luna
sends each touch to the model and speaks a reply a moment later, in one
short line, in character: the prompt has the mood and what you were just
talking about, so a poke mid-argument and one mid-scene play
differently.

- Pokes within a second and a half are one touch ("on the head, 3
  times").
- At most one answer every 12 seconds (`portrait.touch_talk_cooldown`);
  touches in between get the portrait's reaction only.
- Never while you're talking, while a reply is being generated or played, or while the agent
  has walked away.
- Never from the pose studio: clicking the avatar there tests the reaction (it
  plays, and the tip says which one), but the model isn't told.
- It's small: about 40 tokens out at most, no tools, no thinking (on
  llama.cpp the thinking budget is 0; on LM Studio a Qwen3 model gets
  `/no_think`, other thinking models may take longer). Most of the
  prompt is already cached, so it's about a second.
- The touch and the reply go into the history as one short exchange
  ("*touches you on the head*"), so later turns have it, the mood reads it
  like any exchange, and the idle notes pick it up.

On the debug page (`?debug=1`) the zone under the cursor and the mood
band show beside it, with *(nothing set)* where the file has nothing.
Live2D models don't have touching yet.

## Trying models without Luna: the studio

```bash
./studio.sh          # Linux and macOS
studio.cmd           # Windows (not tested there yet)
```

It serves the portrait on its own (port 8793, so it works while Luna
runs too) and opens the debug page, "Studio", in a window of its own with
no address bar, the way `/portrait` opens the portrait: a Chromium-style browser's
app window if you have one (Chrome, Brave, Chromium, Edge or Vivaldi, on the
PATH, as a Flatpak, in `/Applications` on a Mac or in Program Files on
Windows, where Edge always is), else Firefox with its toolbars hidden. It runs in
the background, so there's no terminal to keep open, and it stops by itself
about twenty seconds after you close the window (a reload doesn't stop it).
`./studio.sh --tab` opens it in your usual browser instead, and stops the same
way when the tab is closed. `./studio.sh --fg` keeps it in the terminal, to
watch what it says (Ctrl+C stops it); otherwise that goes to
`~/.cache/ai-voice/studio.log` (on Windows, in `.cache\ai-voice` in your user
folder). `portrait.browser` picks the browser for both
windows.
Everything is in the panel:

- **model**: everything in `portrait/models`
- **view**: bust, face or full body; hologram, see-through background,
  and a demo that acts out a conversation on a loop
- a button for every gesture, expression and reaction

`h` hides the panel. Picking a model there only previews it; Luna keeps
the one in its settings. With Luna running, /pose opens
`http://127.0.0.1:8792/portrait/?debug=1` in a window of its own, with the same panel.

## Switching models

Out of the box it's Luna's own model, the branded robot in
`portrait/models/luna/robot_default.vrm` (made in VRoid Studio, ships
with the repo). Drop a model into `portrait/models/` (a Live2D model's folder, a
`.vrm` file, or a line face's `.face.json`) and switch to it from Luna:

```
/portrait models          list what's there, with the one in use marked
/portrait use 2           switch by number
/portrait use robot       or by any part of its name
```

The choice is saved to `config.json`, and an open portrait reloads with
the new model straight away. A Live2D model straight out of its zip
usually works as it is; `add_live2d.py` (below) tidies one up first if
its file names are messy or its expressions aren't listed.

## Live2D models

```bash
python portrait/add_live2d.py ~/Downloads/1_希格雯.rar --name sigewinne
```

That's the Sigewinne model from
[vtuber-nook](https://vtuber-nook.com/asset/721/free-live2d-live2d-model-genshin-sigewinne/),
which is what the screenshot shows. On Fedora, opening the `.rar` needs
`sudo dnf install unrar` (from RPM Fusion). `7z` or `bsdtar` work too, or
extract it in your file manager and pass the folder.

This copies the model into `portrait/models/<name>/` with plain file
names, registers any `.exp3.json` expressions the model3.json forgot to
list, shrinks 8K textures to 4K (`--texture 0` keeps them), and switches
`config.json` to it. Restart Luna afterwards, then `/portrait`.

The standard Cubism parameters drive it: head angle, eyeballs, eye
open/smile, mouth open and form, cheek, brows and breath. Ears are the
model's own ear-physics parameters, nudged after physics runs, and
they're found by name. Expressions are matched to roles by what they
show (spiral eyes → confused, >< → flustered, tears → sad).

When a model needs any of that spelled out, put a `luna.json` in its
folder. It travels with the model, so switching models switches the
settings too:

```json
{
    "credit": "Art: Koahri, Live2D: Medwok - https://booth.pm/en/items/4711410",
    "live2d": {
        "expressions": {"confused": "squeezed eyes", "flustered": "blush", "sad": "cry"},
        "ear_params": ["Param29", "Param31"],
        "crop": {"top": 0.04, "height": 0.78, "width": 0.8},
        "crop_face": {"top": 0.12, "height": 0.45, "width": 0.55}
    }
}
```

`crop` is the window's view of the model's canvas, as fractions: where
it starts (`top`), how much of the height shows, and how much of the
width has to fit across. The default suits a full-body model, cropped
to the bust. A half-body model, whose canvas is already the bust, wants
a bigger `height` and `width`. `crop_face` is the same for
`?frame=face`. `credit` is for you: free models usually ask to be
credited, and this keeps the line with the model.

A model without a `luna.json` uses `portrait.live2d` from `config.json`,
which is how older setups did it.

A model made in Cubism 5 (its `.moc3` starts `MOC3` then version 5)
needs a recent Cubism Core. The CDN copy is always recent; a local
copy from `get_cubism_core.sh` older than 2023 shows a blank page with
"Unknown error" in the console. Run the script again to update it.

### Using more of the rig

Most Live2D models hang their hair and ears off the head angles, and
their clothes off the body angles, with breathing feeding both. So the
portrait moves the body on its own instead of copying the head:

- **Body:** a slow sway of its own, a change of posture every half
  minute or so, leaning in while you talk, a little hop when the mood is
  happy. The clothes physics swings with it.
- **Breathing:** a breath in that's quicker than the breath out, a
  little different each time, slower when it's late and quiet, and a
  top-up breath before speech starts. Each breath also lifts the
  head and body slightly, so you can see it even on a model whose own
  breath parameter is subtle.
- **Brows and eyes:** worried when a reply came out unsure, one brow up
  when the grounding check flags a guess, furrowed when a tool fails,
  wide-eyed when you talk over the speech, softer when warmth is high. One brow sits
  higher on the side it looks to while the model generates. On Sigewinne the bangs
  hide much of the brows, so this mostly shows through the eyes.
- **Talking and listening:** small nods and brow lifts on the louder
  syllables, and an "mm-hm" nod every few seconds while you talk.
- **Idle:** after a quiet minute it looks around more, and now and then
  stretches. Late at night the eyelids get heavier.

Two settings tune it, under `portrait.live2d`:

| Key | Default | What it does |
|-----|---------|--------------|
| `breath` | `1` | How visible the breathing is. `0` turns it off, `2` is deep |
| `motion` | `1` | How much the body sways and gestures move overall |
| `flip_lean` | `false` | For a rig where leaning in looks like leaning back |

The `?debug=1` page has a button for every gesture and reaction, sliders
for `breath` and `motion` (try values there, then put them in
`config.json`), and a picker that holds any one of the model's
parameters on a slider, named from its display file. That's the way to
find out what an unlabelled parameter like Sigewinne's `Param27` does.

Live2D's Cubism Core comes from Live2D's CDN. For offline use, run
`bash portrait/viewer/vendor/get_cubism_core.sh` once. It's Live2D's code under
their licence, so it's downloaded rather than shipped here. Models you
add are gitignored. They're usually big and always someone else's: the
Sigewinne model is marked personal use only, so check its Booth page
before putting it on stream.

### Hologram

Any model, Live2D or VRM, can be shown as a hologram: tinted towards one colour,
see-through, a glowing edge, faint scanlines rolling slowly up, a slow
breathing glow and a projector glow under the avatar. Every 15 to 35 seconds
the picture tears sideways for a moment, and it always does when a tool
fails or you talk over the speech. It brightens a little while a reply plays.
Nothing in it flashes fast: the effects are kept slow and faint so it's
easy on the eyes, and `"glitch": 0` turns the tearing off altogether.

It's a filter over the finished picture (`portrait/viewer/hologram.js` for
Live2D, `portrait/viewer/hologram3d.js` for VRM), so blinking, talking, the
hair and ear physics and everything else come through it unchanged.

Switch it with `/holo` (or `/holo on`, `/holo off`), or the **hologram
enabled** row in the settings pane's Portrait section. Either one saves the
choice and flips an open portrait straight away. `?holo=1` on the
portrait address forces it for that page (the `?debug=1` page gets
glitch and on/off buttons). The rest of the look is set in config.json:

```json
"portrait": {
    "hologram": { "enabled": true, "tint": "#c37bff", "mix": 0.8,
                  "intensity": 1.0, "glitch": 1.0, "base": true }
}
```

| Key | Default | What it does |
|-----|---------|--------------|
| `enabled` | `false` | On for every launch. `?holo=0` turns it off for one page |
| `tint` | `#c37bff` | The hologram's colour |
| `mix` | `0.8` | How much of the model's own colour is replaced by the tint: `0` keeps its colours, `1` is all tint |
| `intensity` | `1.0` | Overall brightness and opacity. Raise it for dark models |
| `glitch` | `1.0` | How hard the random tears hit. `0` turns them off |
| `base` | `true` | The projector glow and beam under the avatar |

It works in OBS too: with `?bg=transparent` the avatar floats over the stream
as a projection. `/holo` and the settings pane switch it live there as
well; `&holo=1` or `&holo=0` on the URL only sets how the page starts.

### When something's off

| What you see | What to do |
|---|---|
| "couldn't load Live2D's Cubism Core" | Your machine can't reach Live2D's CDN. Run `bash portrait/viewer/vendor/get_cubism_core.sh` once. |
| No reactions | Open `http://127.0.0.1:8792/portrait/?debug=1`. Its buttons fire each reaction by hand, so you can tell the model from the events. |
| Too much or too little of the avatar shows | Add `"crop": {"top": 0.02, "height": 0.42}` under `portrait.live2d`. A bigger `height` shows more; `crop_face` does the same for `?frame=face`. |
| Ears don't twitch | The control panel lists the ear parameters it found. Name them in `portrait.live2d.ear_params` if it found none. |
| The window doesn't float on Hyprland | `windowrulev2 = float, title:^Luna( . Mozilla Firefox)?$`, plus `pin` to keep it on every workspace. |

## The line face: Terminal Luna

<img width="1200" alt="Luna's web chat beside Terminal Luna: lavender line eyes, brows, blush lines and a :3 mouth on a dark purple screen, in the flirty mood" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/terminal-luna.png" />

`portrait/models/terminal_luna/terminal_luna.face.json` is Luna as a face on a
screen: glowing lines on a plain background, the way old sci-fi drew a
computer that talks. `/portrait use terminal` switches to it. It's drawn in
code (`portrait/viewer/face.js`), so there's nothing to download and
nothing to rig.

It gets the same events as the other models:

- **The mood** sets the resting face, from the same `face` numbers in
  `agent/moods.json` the 3D model uses (happy, sad, angry, surprised,
  blush, lids), with arousal's band laid over it. A few moods also rest
  on a mouth of their own: sulky pouts, flirty makes a :3; arousal's go
  over those, slightly aroused a :3, aroused a bitten lip, very aroused
  panting.
- **Feelings** read off the exchange (laughing, embarrassed, playful...)
  play a matching expression, and the emotes show as hearts, a sweat drop,
  an anger mark or a question mark beside the face.
- **Actions in the reply**: `*giggles*`, `*pouts*`, `*bites her lip*`, 😳, 😭
  and the like play the expression, unless gestures are off. Gestures the
  3D model would play (chat commands like `!kiss`, `/portrait wave`) play
  as faces too.
- **The voice** moves the mouth: louder opens it, and each syllable picks
  its own shape (wide for ee and s, round for oh, open for ah).
- **Lewd** (arousal in a band marked lewd: aroused and up) turns the
  blush red, with a soft glow behind it. Never while a stream is tame.
- Blinks, glances, breathing, listening nods, thinking dots, a zzz while
  dozing, and notes floating by when music is playing, all on their own.

The expressions: wink, heart, surprised, laugh, giggle, happy, thinking,
curious, confused, nod, no, pout, huff, shy, flustered, kiss, cry, angry,
shrug, ah, yawn, sleepy, boop, blep, smug, hug, and the lewd ones pant,
bite, moan and climax. The control panel (`?debug=1`) has a button for
each, and a menu with every mood.

Everything in the `.face.json` is optional:

| Key | What it does | Default |
|---|---|---|
| `ink` | the line colour | `#9fe8ff` |
| `background` | the screen, when `portrait.background` is `""` (a colour or picture you pick still wins) | `#0b1622` |
| `blush` | the lewd blush and the hearts | `#ff3355` |
| `glow` | how much the lines glow, 0 to 1 | `0.45` |
| `glow_color` | the glow's colour, if not the line colour: a pale line with a strong glow reads as a neon tube | the `ink` |
| `line` | how thick the lines are | `7` |
| `moods` | a mouth or eyes for a mood to rest on, `{"calm": {"mouth": "cat"}}` | |

Copy the file under another name for a second face in other colours.
Clothes, lights, props, touching and the hologram are for the 3D model.
The tags and meaning gesture modes pick body moves, so they're 3D only too;
with the face, actions in the reply still play in any mode but off.

## VRM (3D) models

Point `portrait.model` at a `.vrm` and the same page renders it in 3D
with three-vrm. Blink, the five mouth shapes, the mood expressions and
look-at come from the VRM itself. Ears are nodes named like `Ear_L`, or
listed in `portrait.ear_bones`. VRoid Studio exports VRM models that
work as they are.

### Light strips

Luna's robot model has LED paint at its joints, a light on each side of its
chest, one in its belt and one low on its front. With light strips on, they
glow and react:

- **at rest** they're dark: they only light up for something, then go out.
- **listening**: the ears glow.
- **thinking**: a sweep runs down the body, ears to tail.
- **talking**: they pulse with the voice.
- **a tool fails**: they flicker.
- **you click a part of the avatar**: that part lights up.
- **a gesture with `lights`** (touch_self, cup_breasts, masturbate, climax): they throb
  with it, faster and brighter as it builds, then fade (see `lights` in
  [Gestures](gestures.md)).
- **the mood** picks the colour (unless you pick one): the default pink in
  everyday moods, blue in low ones, red in cross ones, violet in
  tired ones.

Switch them with `/lights` (or `/lights on`, `/lights off`), the **lights
enabled** row in the settings pane's Portrait section, or `/settings`. All of it is live.
To try them without Luna running, open the viewer with `&lights=1` on the
address, or use the **light strips** buttons on the control panel's Effects tab: *light tour* (every reaction in turn, with a caption saying which; press again to stop), *lights on/off*,
*throb* (a 10 s build and release, dark between beats) and *flicker*. The state buttons (talk,
listen, think) and moods drive them too.

| Setting | What it does |
|---|---|
| `portrait.lights.enabled` | on or off (off unless you turn it on) |
| `portrait.lights.color` | empty follows the mood, `own` is the paint's colour, or a colour like `#22e0ff` |
| `portrait.lights.brightness` | 0 to 2, 1 as designed |
| `portrait.lights.voice` | pulse with the voice |
| `portrait.lights.private` | light the chest and groin too |
| `portrait.lights.style` | `neon` (white-hot cores in the colour) or `plain` |

The chest and groin lights stay dark on a stream with lewd off, whatever
`private` says. `?lights=1` or `?lights=0` on the portrait URL overrides
the setting for that page (an OBS source, say).

**The maps.** The lights come from a `lights/` folder beside the model:
for each lit texture, a glow map (white where it glows, grey for dimmer)
and a zone map (which part of the body each pixel is, as flat colours; the
legend is in `lights.json`). The maps belong to the model they were made
from: other models in the same folder, like the human ones beside the
robot, get no lights. `portrait/lights.py` makes them:

```
python3 portrait/lights.py models/luna/robot_default.vrm \
    --panel chest=source/layers/chest-led-pearl-slot-v4.png \
    --panel navel=source/layers/belly-led-pearl-rose-v1.png \
    --panel groin=source/layers/bikini-led-pearl-slot-v2.png \
    --private chest=source/templates/guide_bra.png \
    --private groin=source/templates/guide_panties.png
```

It finds the strips by their paint (hot pink; `--color` for another
colour), and each pixel's zone from the bones that move it. `--panel`
names an LED by the layer you painted it with; `--private` marks what's
under a bra or panties template. Re-run it after you change the texture.

You can fix the maps in GIMP: paint white on the glow map to add a strip,
black to take one away. Re-running keeps your edits unless you pass
`--force`. Another model gets lights the same way, as long as its strips
are painted in one bright colour.

### Gestures

A 3D model moves more than its head. The avatar waves, hugs, jumps, shrugs,
and does small idle things:

| What | When |
|------|------|
| Wave | You say hi or bye and the reply says it back, on wake-up, or the reply contains `*waves*` |
| Hug | You ask for a hug, or the reply contains `*hugs*` (or 🤗). Arms out to you, eyes closed |
| Jump, bounce | The reply contains `*jumps*`, `*bounces*`, `*hops*` |
| Shrug | A tool fails, or the reply contains `*shrugs*` |
| Stretch, look at its hand, tuck its hair | Idle, every half minute or so |
| A hand gesture during speech | Now and then mid-sentence |
| Tail wag | With the happy ones, and when warmth rises |
| Blow a kiss, shy | Affectionate ones, for role-play: fingers to the lips then blown your way; hands together at the chest, looking away, then a peek. Only in your own conversations: never from stream chat, and never offered in a chat room's turn |
| Cry | The reply contains `[cry]`, or the mood stays deeply sad for several seconds: tears well on the lower lids, streak down the cheeks with drops running along them, and the cry gesture adds a lowered head, shoulders hitching with sobs and a hand wiping each eye. They dry slowly. `"vrm": {"tears": {"left": [u, v], "right": [u, v], "length": 0.3}}` in luna.json moves them for a non-VRoid face |
| Coffee | From [the nightstand](#the-nightstand): a mug in both hands, with a sip every few minutes that raises energy a little, until the cup is empty (the cup's `minutes`, 40). `/coffee` pours one now, `/coffee sip`, `/coffee off`. Settings: the cup in [`portrait/nightstand.json`](#the-nightstand) |
| Reading | From [the nightstand](#the-nightstand): an open book (*The Moonlit Library*), with a page turn or a look up at you over it every minute or so. When you talk, or presence sees you come back, the avatar looks up and puts it down. Each time it's out the model reads [a chapter](#the-book). `/read` starts it now, `/read off` stops, `/read page` and `/read look` for the moves. Switch: the book in [`portrait/nightstand.json`](#the-nightstand) |
| Music | With the listening service set up ([music.md](music.md)), energetic music gets the avatar dancing in time with it, calm songs get a nod on every beat or a slow sway, and rave styles sometimes bring out the rave set, glow sticks pulsing on the beat. `/music` shows the last analysis |
| Sticky notes | When the model sets a reminder, the avatar scribbles it on a little yellow sticky note, and when it comes due it holds the note up beside its face, your words written on it, while the reminder is spoken. Alarms ring instead. Skipped while the hands are full or it's dozing. Setting: `portrait.sticky_notes` |
| The plushie | From [the nightstand](#the-nightstand): Mochi, a little lavender moon-cat plushie with pink ears and paw beans, held close, with a squeeze every minute or so until he's put back. Falling asleep keeps him in the avatar's arms. `/plushie` now, `/plushie off`, `/plushie squeeze`. Switch: Mochi in [`portrait/nightstand.json`](#the-nightstand). The model is `portrait/props/plush.glb`, made in `portrait/source/props/plush/plush.blend` |
| Dozing off | Late at night (22:00 to 6:00) when nobody has talked for 20 minutes and the portrait is open, the avatar settles, pulls a blanket round its shoulders and dozes: eyes shut, head down, slow deep breaths, a nod now and then and a little zzz off its head. When you talk, or presence sees you come back, it wakes with a start, stretches, and the blanket comes off. A book or a coffee goes back on [the nightstand](#the-nightstand) first (the book without a look up); Mochi stays, and so does a blanket that was already on. The prompt records the dozing, so the reply can mention it. After 90 minutes it wakes by itself. Not while arousal is in the aroused band or a grudge is running. `/doze` starts it now, `/doze off` ends it. Settings: `portrait.dozing.*` (`from` and `to` hours, `after` minutes of quiet, at most `minutes` asleep) |
| Blush | Rises with a hug, a kiss or shy, when warmth jumps (flustered, then fading over a few seconds), and a little while warmth stays high |

### The nightstand

Things the avatar can have with it: as shipped, a book, Mochi the plushie, a
coffee cup, glow sticks, a blanket and a binky. The glow sticks and the binky ship
switched off; switch them on in the settings page's Nightstand section. Nothing
comes out by the clock or the mood. The model picks:

- **in conversation**, with the `use_nightstand` tool. Writing "*hugs Mochi*"
  without calling it changes nothing on screen;
- **in free time**, with the `nightstand` choice
  ([Learning](learning.md#free-time-what-the-model-picks)).

Or you hand it something:

```
/nightstand              what's out, and what's still on it
/nightstand mochi        take something out (book, mochi, cup, glowsticks, blanket, binky)
/nightstand off mochi    put it back
/nightstand off          put everything back
```

`/read`, `/plushie`, `/coffee` and `/blanket` do the same for one thing each.

Held things take both hands, so only one is out at a time: taking one puts the
other back. The book, Mochi, the cup and the glow sticks (one in each hand) are
held; the blanket and the binky are worn and go with anything. What's out stays
out until it's put back, over a restart too, except that:

- the book goes down when you talk, and isn't picked up again after a restart;
- dozing off puts back what's in the hands, except Mochi;
- walking away puts down whatever is in the hands.

The situation block says what the avatar has with it, so the model can mention
it. It needs a 3D model: a Live2D one or a line face can't hold anything.

#### Its own file

Everything about the nightstand is in `portrait/nightstand.json`, not
`config.json`. That file is yours and never pushed: the first start makes it
from the shipped `portrait/nightstand.example.json`, the way `config.json` is made
from `config.example.json`. A thing an update adds to the example is added to
yours once; one you take out stays out (the list of what's been added is
`"_added"`, at the end of yours). One line for each thing:

```json
"cup":     {"enabled": true, "name": "your coffee cup", "out": "your coffee cup in your hands", "short": "the coffee cup",
            "hands": true, "words": ["cup", "mug", "coffee"], "minutes": 40, "sip_minutes": 4, "wake": 0.03},
"blanket": {"enabled": true, "name": "your blanket", "out": "your blanket round your shoulders", "short": "the blanket",
            "hands": false, "prop": "blanket", "words": ["blanket", "blankie"]},
```

| Key | What it is |
|---|---|
| `enabled` | On the nightstand or not (`true` or `false`; anything else counts as on, with a line in the log). Also in the Nightstand section of the settings page, which saves to this file; a reset there puts back the shipped value |
| `name` | What it's called on the list of what's there: "your blanket" |
| `out` | Where it is once it's out: "your blanket round your shoulders" |
| `short` | What it's called in a list: "the blanket" |
| `hands` | `true`: held, one held thing at a time. `false`: worn, with anything |
| `words` | What people call it, for the tool, free time and `/nightstand`: letters and digits in any language, with spaces, hyphens and apostrophes. A word with other symbols in it ("c++") is left out, with a line in the log. Japanese and Chinese words are found without spaces around them |
| `prop` | Its model in `portrait/props/`, by name without `.glb` |
| `keeps_asleep` | `true`: stays in the arms when the avatar dozes off (Mochi) |

The cup also has `minutes` (how long a cup lasts), `sip_minutes` (about how
often it sips) and `wake` (how much each sip lifts energy, 0 for none). Changes
count from the next message, with no restart.

Keys starting with `_` are notes. A thing's own name (`"cup"`) is lower-case
letters, digits and underscores, and anything but the book, Mochi and the cup
needs a `prop`: a thing that doesn't fit is left out, with a line in the log.
What an entry leaves out has a default: `name` "your fan", `short` "the fan",
`words` its name, `hands` false.

The settings page and `/set nightstand.<thing>.enabled` save to your file, one
line for each thing, so a file you laid out by hand comes back one line per thing
after the first save there. A file that can't be read (a missing comma) leaves
what was read before standing, and the log says why; a save then names the file
and what's wrong with it. Broken already at the start, the nightstand is empty
until it's fixed.

A thing switched off isn't on the nightstand for the model to pick, and one
that's out goes back. What the `use_nightstand` tool and the free-time choice
say is built from the file each turn, so the model never hears about a thing
that's switched off. `/read`, `/plushie`, `/coffee`, `/blanket` and
`/nightstand` still hand it over.

**A new thing** is a new entry with a `prop`. Drop its `.glb` into
`portrait/props/`, place it once in the pose studio's prop tab, and add a line:

```json
"fan": {"enabled": true, "name": "your paper fan", "out": "your paper fan in your hand", "short": "the fan",
        "hands": true, "prop": "fan", "words": ["fan", "paper fan"]},
```

The model can then take it and put it back, and `/nightstand fan` works. It
shows where the pose studio placed it in the hand, with no moves of its own: the
book, Mochi and the cup are the ones with routines (`life/reading.py`,
`plushie.py`, `coffee.py`). Something worn somewhere else, like a hat, needs
`"bone": "head"` in its entry in `portrait/props/props.json`, next to its
placement, the way the pacifier has it.

The rave set (`music.rave`) shows the same pacifier and glow sticks. The
portrait has one of each, so nothing is shown twice, and the set going at the
end of a song leaves the ones the avatar took from its nightstand. The rave set
always uses the props named `pacifier` and `glowstick_pink`, whatever `prop` the
binky and the glow sticks have in the file. A rave song's set is the portrait's
own, so Luna doesn't know the glow sticks are in the hands: if the model takes
the book then, the portrait puts the glow sticks down first. Dozing off has its
own blanket (`portrait.dozing`).

Before 2027-01-02 the nightstand's settings were in `config.json`
(`portrait.reading`, `portrait.plushie`, `portrait.coffee`, then for a day
`portrait.nightstand`). The first start after the update moves your values into
`portrait/nightstand.json` and takes them out of `config.json`. Anything that
can't move (a thing the nightstand doesn't have, a switch that isn't on or off, a
number that isn't one) is named in the start-up note.

### The book

*The Moonlit Library* is a story in twelve chapters
(`life/books/moonlit_library.md`), and the model really reads it, one chapter
each time the book is out. After half a minute of quiet, the whole chapter goes
to the model in the background, and it writes a note of a few sentences on what
happened and what it made of it. The bookmark moves on once the note is written,
so a chapter you interrupted is still the next one. After the last chapter it
starts again from the first.

In conversation the prompt holds that note, not the chapter. For more than the
note has, `ask_memory` finds the passages, only from chapters already read, so
it can't give away the ending.

```
/read                    the book out now, at the bookmark
/read notes              every note so far, and which chapter is next
/read chapter 3          move the bookmark
/read off                put it down
```

The notes are kept with the free-time entries, so `/freetime` and the
**Journal** tab of the memory page show them too, and forgetting one there
forgets it. The page drawn on the 3D book is the opening of chapter seven,
wherever the bookmark is.

### The pose studio: making gestures without code

<img width="1210" alt="The debug viewer: the gesture list on the left, the full-body model in the middle, and the pose studio on the right with a timeline, view buttons and sliders to turn each bone" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/pose-studio.jpg" />

The debug viewer (`?debug=1`, "Studio" in the browser tab) has two windows. The **control panel** on the
left *plays* things and keeps looks as pictures. Its tabs:

- **Model:** which model, the view (bust, face, full body, background, hologram) and the tune sliders.
- **Mood:** the portrait state (idle, listen, talk, think), the mood grid (warmth down the side,
  energy across the top, grudge at the bottom: click a cell to set that mood; the current one
  is lit), an **arousal** slider from put off to aroused on top of it, the face extras (blink,
  fluster, tears) and the idles that mood can play.
- **Moves:** the gesture menu (▶ plays, ✎ edit opens it in the pose studio, 🎬 the studio
  itself), clothes and underwear sets, where the avatar looks, ears and tail, and clips.
- **Effects:** hologram, light strips, emotes and the red bum slider.
- **Cards:** see [Cards](cards.md).

The **pose studio** on
the right *makes and changes* gestures (the 🎬 button in the control panel brings
it back). Both drag by
their title bar, resize from the corner, fold to their title bar (▾) or tuck
into the dock at the bottom left (–); they remember where they were.

**First steps: change a gesture**

1. Pick it in the studio's **gesture** menu at the top (or pick it in the
   control panel's gestures menu and press **✎ edit**). It opens on its first
   key, with the avatar holding that pose.
2. Go to the moment you want on the **timeline** under it: click it, or
   *◀ key* / *key ▶* to jump between keys (the diamonds).
3. On the **Pose** tab, click the part of the avatar to change and drag its rings
   or sliders. That changes the key at that moment (or makes one).
4. **▶ play** to watch it, then **save**.

**First steps: make a new one**: *✚ new gesture* in the same menu, pose the avatar,
move along the timeline, pose it again, play, *save* (it asks for a name).

**At the top, always:** the gesture menu (*✕ close* in it lets go of the gesture and puts any prop away), *save*, *save as…*, undo ↶ / redo ↷,
a line saying what you're editing and where you are ("editing coffee_pickup ·
1.60 s of 2.2 · on key 3 of 4", with *not saved* when it's changed), the
camera (*front*, *¾*, *side*, *back*, zoom), the timeline, *▶ play* and
*loop*, and *start / stop posing* (posing: the avatar holds the pose you're making;
touching a slider starts it). Then the tabs:

- **Pose** - click a part of the avatar (or pick a bone from
  the grouped list, ◀ ▶ to step through) and drag x / y / z / twist.
  Rotation rings on the bone (on the Pose tab only), like a 3D program's: x (red), y (green),
  z (blue) and twist (white), each sitting the way its slider really turns
  it, a cone showing which way + goes; the near half is bright, the far
  half faint, inside an outline, so it reads as a ball. Drag a ring to turn
  the bone (shift: 15° steps), or slide along one seen edge-on; hovering
  one lights it up. They stay the same size
  on screen in any frame. *−* / *+* nudge by 0.05 (shift: finer), double-click a
  slider for 0, and a bone you haven't touched starts at its rest pose,
  not in a T-pose. *mirror* poses the other side to match. The chips show
  what this key moves (click one to pick it). *hand* curls all the
  fingers at once (*open*, *fist*). *face* sets blush, smile, mouth,
  blink... at that moment. *copy bone* / *copy pose* give lines to paste.
  Switching bust / face / full body on the control panel no longer reloads,
  and any other reload (model, hologram...) picks your work back up.
- **Keys** - the keys in this gesture (click one to go there), *+ key here*,
  *copy* / *paste key*, *delete key*, move a key by half a second, and the
  *length*. On the timeline at the top, keys are the diamonds, the yellow
  line is where you are, emotes and the sound are marked underneath; click
  to go somewhere, drag a key to move it.
- **keyboard** - space play/stop · ← → previous/next key · K add a key ·
  Del delete it · Ctrl+Z undo · Ctrl+Y (or Ctrl+Shift+Z) redo. The ↶ ↷
  buttons do the same. Undo takes back poses, keys and where a prop sits in
  the hand alike (one drag is one step), and works straight after using a
  slider. A refresh keeps your gesture and a prop you've moved but not saved.
- **Details** - the name, what it's for (*about*, which is what the model gets),
  the words in a reply that play it, fade in/out, 🔒 / 🔥 / 🧍, the bands
  and moods it idles in, the bands and moods it's offered as a
  tag in, which touches play it (and in which moods), a sound from
  `portrait/sounds/` (from a point or random, for how long), emotes at set
  times, and the tail (swish, or lifted and held). Anything in the file the
  form doesn't show (a dance's `bpm`, `sob`, a note's `place`, `osc`...) is
  kept as it was when you save.
- **Chain** - gestures one after another (*+ add*, ↑ ↓ ✕), played and saved
  as one chain.
- **Prop** - something in the avatar's hand, like the coffee mug. Opening a
  gesture made with one (like coffee_pickup) puts it in the hand; otherwise
  pick it and the hand, then move it (*x y z*, in metres, in the hand), turn it and size
  it, and it follows along live. On the avatar, the prop gets handles like Blender's:
  drag a red / green / blue **arrow** to slide it along x / y / z, or a **ring** to
  turn it (shift: 15° steps); they point the way + goes on the matching slider; pose the arm on the Pose tab to check it
  from every side (go to the key where it's held). *save placement* keeps where it sits for every gesture
  (`portrait/props/props.json`). Under *this gesture*: whether it's made
  with the prop (it's in the hand when you open it), *at* which second it appears or goes (*now*
  takes the timeline's time), and whether the last pose is held while it's
  carries it. A `.glb` dropped in `portrait/props/` shows up in the list
  as a new prop; name its gestures `<prop>_pickup` and `<prop>_putdown` and
  they're the ones that pick it up and put it down. What sets that off is
  still code: `life/coffee.py` is the example to copy.
- **Clothes** - the clothes piece by piece, on a model whose clothes are
  separate pieces (a VRoid export keeps them separate): a box per piece
  (*top*, *tie*, *bottoms*...) and *dressed* / *underwear* for all of them.
  The boxes follow along while a gesture takes something off. **👕 all back
  on** under the gesture menu puts everything back on too, and playing an
  undress gesture (from the menu or ▶ in the studio) puts back what it takes
  off first, so it can be played again and again.
  Taking a piece off hides it; the body underneath is whole, so nothing is
  reloaded. Which piece is which is guessed from where it sits on the body; a
  model can name its own in `<model>.outfits.json` next to it,
  `{"pieces": {"CLOTH_02": "top"}}` (part of the material name, then the
  label); a model that isn't VRoid's names all of its pieces there (see *The avatar's
  clothes* in [The companion](companion.md)). Cat ears, a tail, horns and wings are never clothes. It isn't
  saved with a gesture; what's on is kept per model and changed the
  same way as in conversation (see *The avatar's clothes* in [The companion](companion.md)).

**save** writes `portrait/gestures/<name>.js` - plain data, the same shape as the
hand-written files - and it plays straight away (other menus show it after
a reload). Saving over an existing gesture asks first and keeps the old file
in `portrait/gestures/backup/`. Saving only works from your own machine,
like everything else on the portrait server.

Torso and head bones are `'+'` (added on top of the breathing), like the
gesture files write them. Made from helpers like `both()` in code? A gesture
saved from the studio comes out as plain numbers, which is fine.

### Cards

The control panel's **Cards** tab saves the look as a picture: a trading card
that carries the model, look, clothes map, voice and your own gestures, to
switch between looks or share one. See [Cards](cards.md).

### Writing a gesture in code

The full guide, with how it all works, is its own page: [Gestures](gestures.md).

Each built-in gesture is a file in `portrait/gestures/`: `wave.js`,
`hug.js`, and so on. A new file there is a new gesture, picked up on the
next page load with nothing else to edit: it gets a button in the viewer,
`/portrait <name>` plays it, and an `about` line offers it to the model as a tag.

```js
// portrait/gestures/hand_on_heart.js
import { fingers } from './_pose.js';

export default {
  about: "touched, grateful",      // offered to the model as [hand_on_heart]
  dur: 3.0, fade: [0.5, 0.6],
  keys: [
    [0.0, { rightUpperArm: [0, 0.8, 1.15], rightLowerArm: [0, 2.15, -0.15], ...fingers('right', 0.2),
            '+head': [0.08, 0, 0.1] }],
    [3.0, { rightUpperArm: [0, 0.8, 1.15], rightLowerArm: [0, 2.15, -0.15], ...fingers('right', 0.2) }],
  ],
  expr: { blush: 0.5, happy: [[0, 0], [0.8, 0.5]] },
};
```

Rotations are `[x, y, z]` in radians on the standard VRM bone names
(`rightUpperArm` z: 0 is straight out, 1.22 hanging down; `rightLowerArm`
z negative bends the forearm up, a 4th number twists it; `'+head'` and
`'+spine'` add on top of what's already playing). `_pose.js` has the helpers:
`both()` mirrors a pose to both arms, `fingers(side, curl)`, `open(side)`.
Other keys: `idle: true` (plays as an idle move), `left: true` (also a
left-handed `<name>_left`), `private: true` (never from stream chat),
`view: 180` (no keys: swings the camera round the avatar instead - `turn_around`,
`turn_side`, `face_me`; the avatar turns when asked, back to the front after 120 s),
`lewd: true` (plays only while arousal is in a band marked lewd,
unless you ask for it by name, and never while a stream with lewd off is live - see
[Moods](moods.md#streams-where-lewd-isnt-allowed)), `chain: [...]` (other
gestures in turn, instead of keys),
`osc` (a wobble), `hips` (lift the avatar, metres). The header of
`portrait/viewer/gestures.js` lists them all.

### Animation clips (.vrma)

The built-in gestures are poses typed in as numbers. For real motion,
record or keyframe a clip and drop it in `portrait/animations/`:

| File | Plays as |
|------|----------|
| `wave.vrma` | the wave: replaces the built-in one everywhere (tags, chat, `/portrait wave`) |
| `wave-2.vrma`, `wave-3.vrma` | more waves, one picked at random each time |
| `happy_dance.vrma` | a new gesture, `happy_dance`: `/portrait happy_dance`, a button in the viewer |
| `private/anything.vrma` | private: never played from chat, only offered in your own turns |

New clips show up within 20 seconds, no restart (reload the viewer to
see them there). The viewer has a button per clip under **clips**, with
🔒 on private ones, and lists any file that wouldn't load.

Settings per clip go in `portrait/animations/clips.json` (or
`private/clips.json`), keyed by file name without `.vrma`.
`clips.example.json` shows them all:

| Key | What it does |
|-----|--------------|
| `as` | play as this gesture instead of the file name |
| `about` | offer it to the model in tags mode, with this as when to use it. Without it, the model never picks the clip (it still plays from `/portrait`, the viewer, and as a built-in it replaces) |
| `idle` | joins the idle moves |
| `talk` | joins the hand gestures played during speech |
| `loop`, `repeat` | loop the clip `repeat` times (default 3) |
| `speed` | `0.5` half speed, `2` double |
| `look` | keep the avatar's own head and eyes (still looking at you) instead of the clip's |
| `private` | same as being in `private/` |
| `expr` | expressions to hold while it plays, `{"happy": 0.7}` |
| `fade` | seconds to blend in and out, `[0.45, 0.55]` |

Clips play on the standard VRM skeleton, so one recorded on any model
plays on every VRM. The breathing, blinking and lip-sync carry on
underneath; a clip's own facial expressions are mixed in.

Making clips: [XR Animator](https://github.com/ButzYung/SystemAnimatorOnline)
records one from your webcam and exports `.vrma`; Blender with the VRM
add-on keyframes and exports them; VRoid publishes free samples. Check a
clip's licence before it goes in a public repo.

**How replies set them off** is up to you: the **gestures** row in
the settings pane's Portrait section (space cycles it), or `/portrait
gestures <mode>`.

| Mode | How | Cost |
|------|-----|------|
| `keywords` (default) | Only `*hugs*`, `*waves*`, 🤗, a described move like "(waves hello)", and your hi or hug request. Nothing is added to the prompt, so it never changes how replies read | Nothing |
| `tags` | The model picks. A line in the prompt lets it put one hidden tag like `[hug]` where it fits; it's cut out before anything is shown, spoken or saved, and sent to the portrait. Keywords catch what it leaves out. A bracketed action that isn't a tag, like `[blushing]`, is shown as `*blushing*` and read like other actions | About 50 prompt tokens for a few gestures that fit the mood (`portrait.gestures_offered`) and a few output tokens when one is used. No extra time |
| `meaning` | After the reply, the embedding model compares what was said with a short description of each gesture, and plays the one that clearly beats "an ordinary reply". Keywords as a fallback | One embedding call per reply, 10 to 30 ms, off the turn's path. Needs the embedding server; without it this is keywords only |
| `off` | Nothing from the conversation. Idle moves and chat still work | Nothing |

The tag line only goes in the prompt while the portrait model is a 3D
one. In `meaning` mode the log shows every score
(`gestures  hug  hug 0.61 none 0.55 ...`), and `/portrait meaning <some
text>` scores a line by hand. If gestures play too often, raise
`portrait.meaning_margin` (default `0.04`); too rarely, lower it.

**The blush.** VRoid paints the cheeks into the face texture, so there's
no blush expression to turn up. The portrait lays a second copy of the
face skin over it, sharing its skeleton and shape keys, with a pink glow
in the cheek area of VRoid's face layout; it fades in and out and moves
with every expression. A model with its own `blush` expression uses that
instead. The viewer's **tune** section has a blush slider for trying it
(left end is automatic). Per model, in its folder's `luna.json`:

```json
{ "vrm": { "blush": { "left": [0.33, 0.61], "right": [0.67, 0.61], "size": 0.075,
                      "color": "#ff5f86", "strength": 0.65 } } }
```

`left` and `right` are where the cheeks sit in the face texture (0 to 1
from the top left); `"enabled": false` turns it off.

**Chat can set them off too.** Every message in stream chat (Twitch,
YouTube, IRC, pomf) and Discord reaches the portrait, answered or not:

| In chat | The avatar |
|---------|-----|
| `!wave` `!hug` `!jump` `!bounce` (`!dance`) `!shrug` `!stretch` | Does it. Anyone can, once every few seconds |
| `!kiss` (`!blowkiss`) `!bashful` (`!blush`) | Blows a kiss / goes bashful. Same cooldown |
| `!turn` `!side` `!front` | Swings the view round the avatar: its back (again to turn back), its side, the front. Back to the front on its own after 2 minutes |
| A hug for the agent: `*hugs Luna*`, `hug luna`, 🤗 | Hugs back |
| Someone's first message is hi, hey, o/, 👋 | Waves |
| bye, gn, cya | Waves |
| pog, hype, let's go | Sometimes jumps |
| lol, lmao, 😂 | Sometimes bounces |

Chat triggers are rate-limited (five seconds between commands, twelve
between the rest) so a busy chat doesn't keep it flailing.
The **chat gestures** row in the settings pane turns them off, or
`"portrait": {"chat_gestures": false}`.

`/portrait wave` (or `hug`, `jump`, `bounce`, `shrug`, `stretch`, `kiss`, `shy`,
`look_hand`, `tuck_hair`) plays one by hand, good for a stream. The
`?debug=1` page has a button for each.

They're built on the standard VRM skeleton (one file each in `portrait/gestures/`), so
they work on any VRM model, including VRoid ones and outfits made from
the same base. The tail wag looks for spring bones named like `tail`.
Live2D models keep their own motions.

If `portrait.model` points at a file that isn't there, the portrait
falls back to Luna's robot model (or Sigewinne if that's missing too)
and says which file it couldn't find.

`portrait/viewer/vendor/build.sh` rebuilds the two bundled libraries
(three.js + three-vrm, pixi.js + pixi-live2d-display) if you ever want
newer ones.
