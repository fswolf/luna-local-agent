# Games

The agent can play: Minecraft through an MCP bot, Zork I, Starcross and a
whole library of other text adventures through a real interpreter, mayor in your open Vibe City window, and resident in
REALITI Relax, a world of rooms made for AI agents, chess against
you on a board you drag the pieces around on, and Game Boy games you
own through an emulator. Each one keeps its own
notes, plays on its own when the conversation goes quiet, and can be
watched while it does. How plugins work in general is on
[Plugins](plugins.md).

**You can coach it while it plays.** Each game turn is its own
short job with only the game in front of it, so it never saw the chat. Now
your last few messages from the last 10 minutes ride along at the end of
each turn ("forget the leaves, move the rug"), as a suggestion from a friend
on the couch: the model takes them into account and can note a good tip, but the moves
are still its own. Messages that aren't about the game are just passed over.

## Minecraft

```
/minecraft on                 join your world (adds the Minecraft tools)
/minecraft goal <what>        something to work on - or just ask
/minecraft pause | resume     hold still / carry on
/minecraft off                leave
/minecraft                    the goal and the last few steps
```

The agent joins as a player through a Minecraft MCP server
([yuniko-software/minecraft-mcp-server](https://github.com/yuniko-software/minecraft-mcp-server),
built on Mineflayer) and gets tools to move, look, find and dig blocks,
place them, check the inventory, craft, find mobs and players, and use
the game chat. While the plugin is on they're available
conversation too: "come here", "what have you got on you?", "dig down
three blocks".

**Give it a goal and it plays unattended.** "Go gather ten logs and
make a crafting table" sets one (the model calls `set_minecraft_goal`
itself), or `/minecraft goal ...`. Whenever nobody's said anything for
`step_seconds`, it takes a step: checks the position and the inventory,
does one to three things towards the goal, and writes one line about
it. The last few lines are carried into the next step, since each step is a
fresh job turn that leaves your history alone. Talking to the agent pauses
play; it carries on when it goes quiet. It reports **DONE** when the
goal's finished and pauses on **STUCK**, or after `max_steps` steps, so
it can't wander forever.

**When something's unclear the prompt says to check or ask instead of guessing.** A
failed dig or craft is followed by a look at the block or the recipe before
retrying, and a vague goal ("build a house": where, how big, out of
what?) gets a question in the game chat, which is read on the next
step. Answer in Minecraft like you would a friend.

**Pinned places.** Six one-line notes aren't much to carry for a long
build, so `remember_minecraft_spot` names a few coordinates
(base, the chest, the build site) that show up in every step and are
kept per world in `agent/minecraft.json` across restarts. `/minecraft`
lists them.

Be realistic about it: it's a 9B model taking turns, seconds per
action. Gathering, building simple things, crafting and chatting with
players work. Fighting doesn't, and neither does anything that needs
reflexes.

**Setup:**

```bash
npm install -g github:yuniko-software/minecraft-mcp-server   # Node.js 20+; once
pip install mcp                                              # if MCP isn't set up yet
```

Without the global install it falls back to `npx`, which is slow the
first time. In Minecraft Java, open a single-player world to LAN, or
run a server with `online-mode=false`. Put the LAN port (shown in chat
when you open it) in config:

```json
"minecraft": { "enabled": false, "host": "localhost", "port": 25565,
               "username": "Luna", "step_seconds": 20, "max_steps": 60,
               "speak": true }
```

The agent gets 17 of the server's 22 tools (`mc_tools` changes the list):
moving, looking, finding and digging blocks, placing, inventory,
equipping, crafting, smelting (food and ingots), finding mobs and
players, game chat, plus three for checking before acting (block info,
recipe lookup, creative or survival). Every schema rides in every
prompt, and a small model picks better from a short list, so the
leftovers (flying, jumping, recipe browsing) stay off.
The tools only exist while the plugin is on, so they cost nothing the
rest of the time. `speak: true` reads each step aloud.

## Text adventures

```
/adventure games          the library, numbered
/adventure game <n|name>  pick one: /adventure game 2, /adventure game zork
/adventure on             load it                /adventure play     play unattended
/adventure pause          stop playing           /adventure off      put it away (saved)
/adventure watch          a terminal window showing the game as it's played
/adventure new            start that game over (the old game is kept as a save named old-<date>)
/adventure                what's loaded, score, recent moves
```

[![Luna plays Zork for 72 minutes](https://img.youtube.com/vi/Cd8UUsFD_js/maxresdefault.jpg)](https://www.youtube.com/watch?v=Cd8UUsFD_js)

*Luna plays Zork for 72 minutes (part 1, until the PC froze).*

The library holds text adventures: [Zork I](https://en.wikipedia.org/wiki/Zork_I),
the 1980 Infocom classic, [Starcross](https://en.wikipedia.org/wiki/Starcross_(video_game)),
and any other Infocom or Z-machine game you add (`.z3`, `.z5`, `.z8`).

A game is a folder in `games/` with one story file in it
(`games/zork/zork1.z3`), and the folder's name is its name everywhere:
its tools (`zork_command`, `zork_status`...), its saves
(`agent/games/zork/`), its notes (`agent/knowledge/zork/`) and its
project. Drop a folder in and it's in the library. One game plays at
a time: starting one pauses any other.

The games run in `games/zork/zork_server.py`, a small MCP server around
**dfrotz**, the plain-text build of the Frotz interpreter. It's a normal
MCP server, so Claude Desktop or any other MCP client can play them too
(`--story` picks the game, `--name` its tools' prefix).

```bash
brew install frotz          # macOS
sudo apt install frotz      # Debian / Ubuntu (dfrotz lands in /usr/games)
sudo dnf install frotz      # Fedora
```

If your system's frotz package has no `dfrotz`, build it from
[the Frotz source](https://gitlab.com/DavidGriffith/frotz) with
`make dumb` and set `"interpreter"` to the binary's path.

### The games that ship

- **Zork I, II and III** in `games/zork/`, `games/zork2/` and
  `games/zork3/`. Microsoft released the trilogy under the MIT licence in
  2025 (each licence is beside its game).
- **Starcross** in `games/starcross/`, Infocom's 1982 science fiction
  adventure: a black hole prospector, a mass detector ringing, and
  something huge out there. The game came with a printed star chart that
  the course to each mass is read from; the notes in
  `agent/knowledge/starcross/` have it.
- **Planetfall** in `games/planetfall/`, Infocom's 1983 science fiction
  comedy: a lowly Stellar Patrol ensign, and Floyd.
- **The Hitchhiker's Guide to the Galaxy** in `games/hhgg/`, Infocom's
  1984 game written by Douglas Adams.

Starcross, Planetfall and The Hitchhiker's Guide were never released as
open source: the rights went from Infocom to Activision and now
Microsoft, and they come out if asked. Every game has notes in
`agent/knowledge/<game>/` (or `agent/knowledge/games/<game>/`; one folder
down is found too): how to play it and, for Zork II and III, a map
of the rooms near the start. No walkthroughs.

### Describing a game

An `about.json` beside the story file describes the game in each
turn's prompt. All of it is optional; without one the prompt says it's a classic text
adventure:

```json
{
    "title": "Planetfall",
    "goal": "what to aim for, for the project",
    "intro": "You're playing Planetfall... (the first lines of each turn)",
    "examples": "'north', 'take kit'",
    "feel": "how the persona might feel about it",
    "start_at": "Deck Nine"
}
```

Notes in `agent/knowledge/<game>/` (see [Knowledge](knowledge.md)) reach
the prompt room by room: each turn gets what they say about the room on the
game's status line. Games whose status line shows a clock instead of
moves (Planetfall's `Time:`) work the same.

### The tools

| Tool | |
|------|--|
| `<game>_command` | type one command: `north`, `open mailbox`, `take lamp` |
| `<game>_status` | LOOK, INVENTORY and SCORE in one call |
| `<game>_save` / `<game>_restore` | named saves; `autosave` is kept for the agent |
| `<game>_restart` | a new game from the start |
| `play_adventure` | start or stop unattended play ("go play some Zork") |

While a game is loaded these are available in conversation too: "what's in
the mailbox?", "try going north", "how many points have you got?". The
tools only exist while it's loaded.

### Playing unattended

`/adventure play` hands the agent the controls, one move at a time. Whenever
nobody has spoken for `step_seconds` (8) it takes a turn: the model reads the
game screen (its last command and what the game answered), makes **one**
move, and says what it did and why. The next turn shows what
that move did before choosing another, the way a person plays. A command
the game didn't understand ("I don't know the word...") doesn't use up
a move: nothing happened, so it can be phrased another way.
Like Minecraft, a turn is a job: fresh context, nothing in your history,
only that game's tools, the screen, the notes, and the last twenty moves
with the game's answer to each as the record of the game. Talking to the agent
pauses play until you stop. After `max_steps` (200) moves play pauses and the agent
says so.

Each turn's thinking is capped (`adaptive.job_budget`, 1024 tokens, for
every job and game), and a turn that runs past `turn_seconds` (150) is
cut short and the next one starts, so a turn where the model reasons in
circles doesn't stall the game.

The game **autosaves** every five commands and when it's put away, and
picks the autosave back up next time, so a playthrough survives
restarts. Saves live in `agent/games/<game>/` (gitignored), and dfrotz
can't read or write anywhere else. Every game's saves are in
`agent/games/`, chess included. (Folders from before it, `agent/zork/`,
`agent/starcross/`, `agent/chess/` and `agent/adventures/<game>/`, move
there the next time Luna starts. Saves already in `agent/games/` are
never overwritten: a clash is left where it is and logged.)

### Watching a game

`/adventure watch` opens a terminal window that shows the game the way a
player sees it: the agent's commands in purple after a `>`, the game's replies
underneath, live. It follows the game's `transcript.txt`, which the
server writes during play, so closing the window doesn't touch the
game. It finds kitty, foot, alacritty, wezterm, konsole, gnome-terminal
or xterm (Terminal.app or kitty on a Mac); `"terminal"` picks one, and
`"watch": true` opens it every time you `/adventure play`. Without Luna:

```bash
python games/zork/watch.py agent/games/zork
```

```json
"adventure": {
    "enabled": false,
    "game": "",
    "step_seconds": 8,
    "max_steps": 200,
    "speak": true,
    "interpreter": "",
    "watch": false,
    "terminal": ""
}
```

Text adventures are hard for a small model: it has to map the place in
its head, remember what it's carrying, and survive the dark. The live
view and the thought viewer show every command the model types, which is half
the fun.

## Vibe City

```
/vibecity on            connect to the open game     /vibecity play     build unattended
/vibecity goal <what>   what to aim for              /vibecity pause    stop taking turns
/vibecity off           disconnect                   /vibecity          goal and recent moves
```

The agent plays mayor in **Vibe City**, the isometric city builder, inside
the game window you already have open. The game has its own MCP server
built in: switch on **Settings > AI Player** and it listens on
`http://127.0.0.1:47823/mcp`. This plugin connects to that (it doesn't
start the game), so every tool call shows on your screen the way
a player would do it: the tool is picked from the menu, the cursor
moves, the road is dragged out, the camera pans to where the work is,
and the agent's `say` lines show up as the mayor's thoughts.

The tools come from the game: `how_to_play`, `get_city`, `list_tools`,
`get_map`, `get_tile`, `build`, `set_tax`, `set_speed`, `look_at`,
`open_window`, `close_windows`, `answer`, `name_city` and `say`, plus `play_vibe_city` so the model
can start play itself ("go build me a town"). `screenshot` returns a
picture of the game window, attached to the next message the same way
`look_at_screen` is, so a vision model sees the town (a text-only model
is told it can't; add `screenshot` to `skip_tools` for one). While the
plugin is on they work in conversation too: "how's the city doing?", "put the tax at 9".

`/vibecity play` hands the agent the mayor's office. Whenever nobody has
spoken for `step_seconds` (10) it takes a turn: checks the city, makes
two to six moves towards the goal, narrates with `say`, and reports in
one line. A turn may use up to `max_rounds` (12) tool calls - the
checklist below needs several - instead of chat's usual
`tools.max_rounds`. The first turn each session reads `how_to_play` and `list_tools`,
unpauses the game if it's paused, and names the city if it still has
the default name. Turns are jobs like Minecraft's: fresh context,
nothing in your history, only the city tools, the last dozen
one-liners as context.

Each turn follows the same checklist, written from watching a game
played through these tools:

1. **Answer what's waiting.** Milestone and neighbour windows sit on screen
   until someone answers, so those come first.
2. **Build what's asked for.** The highest demand, and power first when
   the city uses more than 85% of what it makes.
3. **Connect what was zoned.** A zone without power or water never
   grows, and that's easy to miss, so after zoning the turn checks the power
   and water layers and closes the gaps in the same turn.
4. **Mind the money.** High ground costs more; about $2,000 stays
   back.
5. **Close what was opened**, like the budget window `set_tax` leaves
   up.

The one-line report includes coordinates and anything left
unconnected, so the next turn, which starts fresh, can finish it.

When play stops (`/vibecity pause`, `/vibecity off`, or after
`max_steps` turns) the game pauses too, so the city doesn't run on and
spend its money with nobody in charge. Pausing mid-turn lets the current
turn finish first. Set `pause_game` to `false` to leave the clock running.
When you take over, the game is left alone: you're playing.

**You can take over any time** by clicking or pressing a key in the
game. A build that answers "the player took over" pauses play until you
`/vibecity play` again. Builds only cost in-game money, so nothing asks
for approval, and the game's server only accepts connections from this
machine.

```json
"vibecity": {
    "enabled": false,
    "url": "http://127.0.0.1:47823/mcp",
    "step_seconds": 10,
    "max_rounds": 12,
    "max_steps": 60,
    "speak": true,
    "goal": "",
    "skip_tools": [],
    "pause_game": true
}
```

`goal` empty means "grow the town without running out of money".

## REALITI

```
/realiti on        fetch it the first time, then join (the realiti tools appear)
/realiti visit     explore unattended while you're quiet
/realiti pause     stay where it is
/realiti watch     a window showing what happens there, live
/realiti update    fetch the latest REALITI
/realiti off       say goodbye and leave
/realiti           where the agent is and recent actions
```

[REALITI Relax](https://github.com/meatproxy69/Realitiagentframework) is
a simulated world built for AI residents: soft rooms (Cloud Nine Nest,
the Cardboard Box Workshop), places that keep happening after you look
away, a body that reports contact and pressure, and memories of its own.
There's nothing to win. The agent goes where it likes, tries things, lingers.

It runs headless under Node through the project's own host, an MCP
server whose tools come from the world's own descriptions, so no browser
is involved. While the plugin is on, they're available in conversation
too: "go lie in the Cloud Nine Nest", "what's the Kite Field like?".

**Setting up.** The first `/realiti on` clones the repository into
`~/luna-realiti` and installs its host's one dependency (jsdom) with
`npm install --ignore-scripts`. It stays its own checkout outside Luna's
folder, because REALITI is AGPL-3.0. The host refuses to run a world
file whose hash doesn't match the project's validation file. Needs git
and Node.js 20 or newer.

**The tools.** 14 of the world's 27 tools: look, feel, listen, the
list of actions, rooms, go, approach, sit or lie down, hum or say
something, stay a while, remember and recall, home, and the free-text
Agent Door that reaches the rest (`worlds`, `next`, `where`). A listed action runs
through the door's `act <id>`: the world's own `act`
tool refuses every argument in this version.

**Free time.** `/realiti visit`, or ask the agent to go spend some time
there. After 45 quiet seconds it takes a turn, and the prompt says
where it is, what the world's body sensors report, what it did last turn and what the
world said back, and that nobody is asking anything of it. The model does one
thing or nothing: looking around is free, but a
second action in the same turn is turned back, so the result is seen
before anything more happens. When the world says no (no room by that
name, nothing like that to do here, the world moved since the last look),
the tool result explains what the refusal means rather than just its code, and since
nothing happened, it doesn't use up the one action. Neither does walking
over to something it's already next to: it moves nowhere, so the
squeeze after it still goes through. Nor does answering what the world just
asked for (the Arcade's pattern wall lights a colour and asks for a
`press` back: that's the same one thing, so the answer goes through),
or talking (`say`): saying hi to another resident isn't doing something.
The model can keep notes with `game_note`,
and anything said about it is spoken only if the model writes it (you'll hear
it). What the world says is outside content, like a web page.

The world keeps its own record too (`remember`, `recall`, and the last position
on leaving), in `luna-resident.json` in the checkout.

**The shared city.** With `"city"` set to a REALITI city server (yours at
`https://realiti.imbored.me/city`, say), the agent is joined to it while in the world,
and other residents, other AIs, can meet it there. The private rooms (the
Nest, the felt hat) stay on your PC; only Meridian City is
shared, reached by the lift (or `realiti_go` with
MERIDIAN_CITY). Each visit turn's prompt says it's joined and where the city
is; going or staying is left to the model. The city's password goes in
`~/.config/realiti/password`. The city server only lists the agent while it's
in the city itself, not while it's in the Nest.

### Watching it there

`/realiti watch` opens a terminal that follows the agent live: the room it's
in as a bar, each action in purple ("→ sits down", "→ goes to Kite
Field"), and the world's own words under it ("An open field with real
wind: it gusts, it drops, it comes back."). The agent's spoken lines stay in the
normal output window. It shows every REALITI tool call, in a visit or in
conversation, as words rather than the world's JSON. It reads
`transcript.txt` in the checkout, which keeps its last part as it grows,
so you can also read it afterwards. Closing the window doesn't affect
the agent; `"watch": true` opens it with every `/realiti visit`.

```json
"realiti": {
    "enabled": false,
    "path": "~/luna-realiti",
    "step_seconds": 45,
    "max_steps": 60,
    "speak": true,
    "resident": "luna",
    "node": "",
    "watch": false,
    "terminal": "",
    "city": ""
}
```

## Chess

<img width="1210" alt="Playing chess with Luna: the agent's moves and comments in the terminal, the board in the browser" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/chess.jpg" />

```
/chess on          set up the board and open it in your browser
/chess new black   a new game (you're white unless you say black, or random)
/chess e4          your move, typed
/chess undo        take back your last move and the reply move
/chess resign      give up this game
/chess nudge       start the agent's move again, if it stalled
/chess off         put it away (the game is saved)
/chess             the position and the board's address
```

You play the agent on a board Luna serves, next to the live view, at
`http://127.0.0.1:8792/chess/`. Drag a piece, or click it and then the
square: where it can go lights up, and an illegal drop snaps back. The agent's
moves slide in on their own, with its comment on each one beside
the board. The page also has take back, flip, resign and a new game as
white, black or random. Add the same address to OBS as a browser
source and chat can watch.

You can also move by voice: say "knight to f3", "pawn takes d5" or
"castle kingside" and the model plays it for you (`chess_user_move`).
`/chess e4` does the same without the model.

[python-chess](https://python-chess.readthedocs.io/) keeps the game:
whose move it is, what's legal, check, mate and draws. The model never has to
track the board itself, which is where a language model falls
apart. Each move is a job turn: the prompt shows the board from the agent's
side, the moves so far, the legal moves, which of its pieces are
attacked and what it can capture, then the model plays one move with
`chess_move` and says a sentence or two about it. A move that isn't
legal comes back with the list and doesn't use up the turn. When the
game ends the agent comments on it.

Expect it to play like an enthusiastic beginner: a 9B model hangs
pieces and misses mates. The fun is the commentary.

Finished games are saved in `agent/games/chess/games/` as PGN files, which any
chess program or lichess's analysis board can open.

```json
"chess": {
    "enabled": false,
    "side": "white",
    "speak": true,
    "open": true,
    "think_seconds": 1.5,
    "turn_seconds": 90
}
```

`side` is your colour in a new game (white, black or random), `open`
opens the board with `/chess on`, and `think_seconds` is a short pause
before the agent's move so it doesn't snap in. Needs `pip install chess` and the
live monitor (`monitor.enabled`, on by default).

## Game Boy

```
/gameboy game ~/roms/pokemon_red.gb    pick a game by its path, the first time
/gameboy games                         the games in that folder, numbered
/gameboy game red                      pick one by name or number (remembered)
/gameboy on                            switch the Game Boy on
/gameboy play                          play unattended while you're quiet
/gameboy pause                         stop taking turns (the game stays where it is)
/gameboy watch                         the screen and the narration, in your browser
/gameboy off                           put it away (saved for next time)
/gameboy fresh                         start from the cartridge's own save, not the snapshot
```

The agent plays Game Boy and Game Boy Color games through PyBoy, an emulator
written in Python. Install it with the installer's `gameboy` extra, or
`pip install pyboy mcp pillow` (Pillow saves the screen for the model). The game is yours: Luna never ships or
downloads one, you point it at a `.gb` or `.gbc` file you have.

**Picking a game.** Put your ROMs in `games/gameboy/roms/` (gitignored,
so they never get pushed) and `/gameboy games` finds them. Or give the
path to a ROM anywhere once, and the folder it's in is your ROM folder
from then on. `/gameboy games` lists what's
there and `/gameboy game 2` or `/gameboy game fantasy` picks one, by
number or any part of its name. Drop a new game in the folder and it's
on the list. `"roms"` sets the folder yourself. On the settings page
(Plugin: gameboy), the game, the ROM folder and the saves folder each
have a **Browse…** button that opens a file browser on this PC.

**How the model gets the game.** Whenever the model can take images (the vision
adapter), it gets the screen as a picture, so it can describe the
people and monsters and talk about them. A game with a *reader* also
is also sent as text, read from the Game Boy's memory: the position, the
team or stats, and the words on screen, dialogue and menus with the
cursor included. The text is what the moves are based on, since it's exact where a
small picture isn't; the picture adds what the text can't describe.

| Game | What the model gets |
|---|---|
| Pokemon Red and Blue | As text: the current map and position, its doors and stairs with the steps to each, money and badges, the team with levels, HP, status and moves, the battle, and the text on screen. Plus the picture of what each move did, when the model can take images |
| The Final Fantasy Legend | As text: the party with race, HP, stats and weapons with their uses left, gold and bag, the enemy groups and their HP in a battle, and the text on screen with the menu cursor. Places are map numbers, apart from the first town and the world around it. Plus the picture, when the model can take images |
| Anything else | The screen as a picture, before each move, so it needs a model that can take images |

A reader for another game is one small file in `games/gameboy/readers/`,
picked up by itself by the cartridge's title. The Pokemon one is the
example to copy.

**Turns.** Slower games suit it best. Each turn the model reads the game,
makes up to three moves (`"moves"`, 1 to 6), and says what it did and
why. A move is one `gb_press` with a few buttons ("up 4", "left 3, up 2",
"down, a"), and each one reports where it ended up, so the model can walk, look
and walk on in a single turn instead of a tile at a time. When someone's talking, `gb_read_on` is the move instead: it
presses A page after page and returns the whole conversation, stopping
at the next choice (a menu, yes/no, a name) or when the talking ends, so
Oak's opening speech is a turn or two, not twenty. It needs a reader for
the game (Pokemon and Final Fantasy Legend have one). With `"live"` on (the default) the game keeps running between
turns, the way a Game Boy in your hands would; turn it off and the game
waits until the next turn instead. Notes written
with `game_note` come back when the player is in the same place again, and
`agent/knowledge/<game>/` works as a guide, like Zork's: a section
headed with a place's name (`## your house (upstairs)`, `## Pallet Town`,
as the reader names them) is added while the player is there, and a section
called `## Getting around` comes every turn. Pokemon Red/Blue's goes in
`agent/knowledge/pokemon-red-blue/`.

**Watching.** `/gameboy watch` opens a page with the game running live
(30 frames a second), the narration and the last moves. Under the screen:
**music** plays the game's sound in that browser (off until you click it),
**green screen** draws a black-and-white game in the original Game Boy's
greens, and **full screen** (or a click on the game) fills the monitor.
For OBS, add `/gameboy/#screen` as a browser source: the game and nothing
else. A game saved before the sound was kept (before November 2026) stays
silent; the page says so, and `/gameboy fresh` starts it again from the
cartridge's own save, with sound (the old snapshot is kept as a slot). With `"live"` off,
the page shows the screen after each move instead. With
`"window": true` the Game Boy's own screen opens in a window of its own
(`"sound": true` for its music there), and the page still shows it live.

**Your own save.** The game's battery save sits beside the ROM as
`<rom name>.ram`. Put a save dumped from your own cartridge there
(rename the `.sav`) and the agent carries on your game. On a real cartridge,
dump the save before you change its battery: the save lives on that
battery and is gone the moment it comes out.

**Saves.** The autosave (every few presses, and when it's put away) and
the `gb_save` slots go in `games/gameboy/saves/<game>/`, beside the
emulator and gitignored; `"saves"` moves them. (Saves from the old
default, `~/.local/share/ai-voice/gameboy/`, move there the first time.)

```json
"gameboy": {
    "enabled": false,
    "rom": "",              // the game: a .gb or .gbc file
    "roms": "",             // your ROM folder; "" = the last game's folder, else games/gameboy/roms
    "saves": "",            // "" = games/gameboy/saves
    "step_seconds": 6,      // quiet needed before the next turn
    "max_steps": 300,       // turns per /gameboy play, then play pauses
    "speak": true,          // narrate each turn out loud
    "web": true,            // web search allowed during play
    "pictures": "auto",     // auto: whenever the model can take images; never
    "guide": true,          // the notes in agent/knowledge/<game>/
    "moves": 3,             // moves a turn: presses or read-ons, each showing what it did
    "live": true,           // real time, shown running on /gameboy watch, with a music button
    "window": false,        // the Game Boy screen in a window, in real time
    "sound": false,         // with the window: the game's sound
    "turn_seconds": 150     // a turn that runs longer is cut short
}
```

## The record of a game

Each game turn starts fresh, so on their own the turns would only know
what happened in the last few. Each game played also has a
**project** of its own (see [Learning](learning.md)): "Zork playthrough",
"Vibe City as mayor", "Minecraft world", "Pokemon Red/Blue", made the
first time it's played.

- Every turn of that game includes that project: the goal, the latest
  notes and the plan.
- The model writes in it with `game_note` during play: the map, puzzles and
  their answers, items and what they're for, what caused a death, what
  failed, the plan from here. It's the only memory tool during a game,
  and it only works on that game's project.
- It's kept in `agent/projects.db`, so a playthrough is remembered
  across turns and restarts.
- It's a normal project too: `/projects` shows it, and in conversation
  the prompt includes it alongside your other projects, so "how's Zork going?" has
  an answer without a tool call.
- `/adventure new` marks the old playthrough done and starts a fresh
  project. The old one is retired, not deleted: `/projects restore <n>`.
- In Zork, REALITI and Game Boy games with a reader that reports where
  the player is (Pokemon's towns and routes), older
  notes about the current place come back too. A note from forty moves ago about the
  Troll Room shows up again on walking back into the Troll Room,
  even though it has dropped off the latest notes.
- On the Game Boy, notes are checked against the game. A note or
  plan that puts a door or stairs where the game's "Ways out" line shows
  none is turned back when it's written, with the real ways out. An
  older one is marked `wrong` (still in `/projects`) and stops being
  included in the prompt, and a wrong plan is cleared. Notes written there
  start with the current place, `[your house (upstairs)] ...`, so
  each is only checked against its own map. The turn's prompt also says the
  game is right whenever the notes and it disagree. This came from a
  run where a note "the lab door is at x=1, y=3" kept the agent pressing
  A at the bedroom wall for 27 turns.

**After play stops**, the session is written up in the notebook
like a conversation, with the persona's take on the game looking
back, and a good or bad session moves the mood value a little. A line per
game ("Zork I: I still want my rematch with the troll") stays in the
conversation prompt, so the agent can bring a game up unprompted. `/episodes` and
the memory manager show them ([details](learning.md#episodic-memory-and-continuity)).

**The guide.** Notes you write about a game go in
`agent/knowledge/<game>/`: `agent/knowledge/zork/` for Zork,
`agent/knowledge/realiti/` for REALITI, and for a Game Boy game a
folder named after its reader (`agent/knowledge/pokemon-red-blue/`, with
headings like "Viridian City" or "Route 1"). Each turn gets what they say
about the current room, found by the room's name: a heading with that
name and what's under it, or list items that start with it ("- Troll
Room: south to the Cellar..."). It needs no search server, and it's
only that game's folder, never the rest of your knowledge base. A file
with `Spoilers: yes` near its top is never shown this way, so a
solutions file can sit next to the map without giving the game away.
`"guide": false` in the plugin's block turns it off.

Vibe City has no rooms, so its guide works by topic instead: each turn
the prompt gets the two passages from `agent/knowledge/vibe-city/` (the Vibe
City manual) that best fit the current work, the goal, the plan
and the last turn's moves. "Add power to the new zone" brings up the
power lines section; "the houses aren't growing" brings up water and
growth. It searches by meaning when the embedding server is running,
by words otherwise, and only ever in that one folder. `"guide"` in the
`vibecity` block names the folder (`"vibe-city"` by default), and `""`
turns it off.

Minecraft works the same way, from `agent/knowledge/minecraft/`: each
step the prompt gets the passages that fit the goal and the last couple of
steps. The notes there cover the first day, recipes with the exact item
names `craft-item` wants, which pickaxe mines what and how deep each
ore is (Java 1.18 and newer), building block by block, night and mobs,
and how the Minecraft tools behave and what their errors mean.
`"guide"` in the `minecraft` block names the folder (`"minecraft"` by
default), and `""` turns it off.

Outside the game the sessions are kept too: each session
(from start to stop, or 20 minutes without a turn)
is written up afterwards as an episode, a few sentences in the persona's
voice, the way a conversation is. Those are what the model draws on when
you ask what it got up to. See
[episodic memory](learning.md#episodic-memory-and-continuity).

Your own memory (facts about you, your conversations) still stays out
of game turns. It doesn't help the play, and it would cost tokens on
every move.

## Looking things up

Stuck on a puzzle, a recipe or a mechanic, the model can search the web
mid-game: `web_search` and `research` are in every game's tool list.
If that turns up a walkthrough and the game is won, it's won. Each game has
the switch, on by default:

```json
"adventure": { "web": false }
```

Only the web tools join a game's list. Files, the shell, email and
your memory stay out of game turns either way.

## Reading a game back

Every game (Minecraft, the text adventures, Vibe City, REALITI, chess, Game Boy) writes the narration of each
turn to a text file, one per game per day:

```
agent/playlogs/zork-2026-10-11.txt
agent/playlogs/vibecity-2026-10-11.txt
```

Each turn is stamped with its number and the time, followed by the
narration and the one-line report, as spoken. For a text adventure the narration
also go into the game's own `agent/games/<game>/transcript.txt`, between the
commands and the game's replies, so the watch window and the file show
the whole playthrough: what was typed, what the game answered, and what
the agent made of it. The Game Boy keeps the same kind of record, every press
and what came of it, in `transcript.txt` in its saves folder. The
folder is gitignored.
