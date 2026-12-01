# Games

She can play: Minecraft through an MCP bot, Zork I, Starcross and a
whole library of other text adventures through a real interpreter, mayor in your open Vibe City window, and resident in
REALITI Relax, a world of rooms made for AI agents, chess against
you on a board you drag the pieces around on, and Game Boy games you
own through an emulator. Each one keeps its own
notes, plays on its own when the conversation goes quiet, and can be
watched while she does. How plugins work in general is on
[Plugins](plugins.md).

**You can coach her while she plays.** Each of her game turns is its own
short job with only the game in front of it, so it never saw the chat. Now
your last few messages from the last 10 minutes ride along at the end of
each turn ("forget the leaves, move the rug"), as a suggestion from a friend
on the couch: she takes them into account and can note a good tip, but it's
still her game. Messages that aren't about the game she just carries on past.

## Minecraft

```
/minecraft on                 join your world (adds her Minecraft tools)
/minecraft goal <what>        something to work on - or just ask her
/minecraft pause | resume     hold still / carry on
/minecraft off                leave
/minecraft                    the goal and her last few steps
```

She joins as a player through a Minecraft MCP server
([yuniko-software/minecraft-mcp-server](https://github.com/yuniko-software/minecraft-mcp-server),
built on Mineflayer) and gets tools to move, look, find and dig blocks,
place them, check her inventory, craft, find mobs and players, and use
the game chat. While the plugin is on they're her tools in
conversation too: "come here", "what have you got on you?", "dig down
three blocks".

**Give her a goal and she plays on her own.** "Go gather ten logs and
make a crafting table" sets one (she calls `set_minecraft_goal`
herself), or `/minecraft goal ...`. Whenever nobody's said anything for
`step_seconds`, she takes a step: checks where she is and what she has,
does one to three things towards the goal, and writes one line about
it. The last few lines are her memory of the job, since each step is a
fresh job turn that leaves your history alone. Talking to her pauses
play; she carries on when it goes quiet. She reports **DONE** when the
goal's finished and pauses on **STUCK**, or after `max_steps` steps, so
she can't wander forever.

**When something's unclear she checks or asks instead of guessing.** A
failed dig or craft sends her to look at the block or the recipe before
retrying, and a vague goal ("build a house": where, how big, out of
what?) gets a question in the game chat, which she reads on her next
step. Answer her in Minecraft like you would a friend.

**She pins places.** Six one-line notes aren't much memory for a long
build, so `remember_minecraft_spot` lets her name a few coordinates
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

She gets 17 of the server's 22 tools (`mc_tools` changes the list):
moving, looking, finding and digging blocks, placing, inventory,
equipping, crafting, smelting (food and ingots), finding mobs and
players, game chat, plus three for when she's unsure (block info,
recipe lookup, creative or survival). Every schema rides in every
prompt, and a small model picks better from a short list, so the
leftovers (flying, jumping, recipe browsing) stay off.
The tools only exist while the plugin is on, so they cost nothing the
rest of the time. `speak: true` reads each step aloud.

## Text adventures

```
/adventure games          her library, numbered
/adventure game <n|name>  pick one: /adventure game 2, /adventure game zork
/adventure on             load it                /adventure play     she plays on her own
/adventure pause          stop playing           /adventure off      put it away (saved)
/adventure watch          a terminal window showing the game as she plays
/adventure new            start that game over (the old game is kept as a save named old-<date>)
/adventure                what's loaded, score, what she's been up to
```

[![Luna plays Zork for 72 minutes](https://img.youtube.com/vi/Cd8UUsFD_js/maxresdefault.jpg)](https://www.youtube.com/watch?v=Cd8UUsFD_js)

*Luna plays Zork for 72 minutes (part 1, until the PC froze).*

She has a library of text adventures: [Zork I](https://en.wikipedia.org/wiki/Zork_I),
the 1980 Infocom classic, [Starcross](https://en.wikipedia.org/wiki/Starcross_(video_game)),
and any other Infocom or Z-machine game you add (`.z3`, `.z5`, `.z8`).

A game is a folder in `games/` with one story file in it
(`games/zork/zork1.z3`), and the folder's name is its name everywhere:
her tools (`zork_command`, `zork_status`...), her saves
(`agent/games/zork/`), her notes (`agent/knowledge/zork/`) and its
project. Drop a folder in and it's in the library. She plays one game at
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
  the course to each mass is read from; her notes in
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

### Telling her about a game

An `about.json` beside the story file tells her about the game for each
turn. All of it is optional; without one she's told it's a classic text
adventure:

```json
{
    "title": "Planetfall",
    "goal": "what she's aiming for, for her project",
    "intro": "You're playing Planetfall... (the first lines of each turn)",
    "examples": "'north', 'take kit'",
    "feel": "what she might feel about it",
    "start_at": "Deck Nine"
}
```

Notes in `agent/knowledge/<game>/` (see [Knowledge](knowledge.md)) reach
her room by room: each turn she sees what they say about the room on the
game's status line. Games whose status line shows a clock instead of
moves (Planetfall's `Time:`) work the same.

### Her tools

| Tool | |
|------|--|
| `<game>_command` | type one command: `north`, `open mailbox`, `take lamp` |
| `<game>_status` | LOOK, INVENTORY and SCORE in one call |
| `<game>_save` / `<game>_restore` | named saves; `autosave` is kept for her |
| `<game>_restart` | a new game from the start |
| `play_adventure` | start or stop playing on her own ("go play some Zork") |

While a game is loaded these are hers in conversation too: "what's in
the mailbox?", "try going north", "how many points have you got?". The
tools only exist while it's loaded.

### Playing on her own

`/adventure play` hands her the controls, one move at a time. Whenever
nobody has spoken for `step_seconds` (8) she takes a turn: she reads the
game screen (her last command and what the game answered), makes **one**
move, and talks about what she did and why. The next turn she sees what
that move did before choosing another, the way a person plays. A command
the game didn't understand ("I don't know the word...") doesn't use up
her move: nothing happened, so she can say it another way.
Like Minecraft, a turn is a job: fresh context, nothing in your history,
only that game's tools, the screen, her notes, and her last twenty moves
with the game's answer to each as her memory of the game. Talking to her
pauses play until you stop. After `max_steps` (200) moves she pauses and
says so.

Each turn's thinking is capped (`adaptive.job_budget`, 1024 tokens, for
every job and game), and a turn that runs past `turn_seconds` (150) is
cut short and the next one starts, so a turn where she thinks in
circles doesn't stall the game.

The game **autosaves** every five commands and when it's put away, and
picks the autosave back up next time, so a playthrough survives
restarts. Saves live in `agent/games/<game>/` (gitignored), and dfrotz
can't read or write anywhere else. Every game's saves are in
`agent/games/`, chess included. (Folders from before it, `agent/zork/`,
`agent/starcross/`, `agent/chess/` and `agent/adventures/<game>/`, move
there the next time Luna starts. Saves already in `agent/games/` are
never overwritten: a clash is left where it is and logged.)

### Watching her play

`/adventure watch` opens a terminal window that shows the game the way a
player sees it: her commands in purple after a `>`, the game's replies
underneath, live. It follows the game's `transcript.txt`, which the
server writes as she plays, so closing the window doesn't touch the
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
view and the thought viewer show every command she types, which is half
the fun.

## Vibe City

```
/vibecity on            connect to the open game     /vibecity play     she builds on her own
/vibecity goal <what>   what to aim for              /vibecity pause    stop taking turns
/vibecity off           disconnect                   /vibecity          goal and recent moves
```

She plays mayor in **Vibe City**, the isometric city builder, inside
the game window you already have open. The game has its own MCP server
built in: switch on **Settings > AI Player** and it listens on
`http://127.0.0.1:47823/mcp`. This plugin connects to that (it doesn't
start the game), so everything she does happens on your screen the way
a player would do it: the tool is picked from the menu, the cursor
moves, the road is dragged out, the camera pans to where she's working,
and her `say` lines show up as the mayor's thoughts.

Her tools come from the game: `how_to_play`, `get_city`, `list_tools`,
`get_map`, `get_tile`, `build`, `set_tax`, `set_speed`, `look_at`,
`open_window`, `close_windows`, `answer`, `name_city` and `say`, plus `play_vibe_city` so she
can start herself ("go build me a town"). `screenshot` hands her a
picture of the game window, attached to the next message the same way
`look_at_screen` is, so a vision model sees the town (a text-only model
is told it can't; add `screenshot` to `skip_tools` for one). While the
plugin is on they work in conversation too: "how's the city doing?", "put the tax at 9".

`/vibecity play` hands her the mayor's office. Whenever nobody has
spoken for `step_seconds` (10) she takes a turn: checks the city, makes
two to six moves towards the goal, narrates with `say`, and reports in
one line. A turn may use up to `max_rounds` (12) tool calls - the
checklist below needs several - instead of chat's usual
`tools.max_rounds`. Her first turn each session reads `how_to_play` and `list_tools`,
unpauses the game if it's paused, and names the city if it still has
the default name. Turns are jobs like Minecraft's: fresh context,
nothing in your history, only her city tools, her last dozen
one-liners as memory.

Each turn follows the same checklist, written from watching a game
played through these tools:

1. **Answer what's waiting.** Milestone and neighbour windows sit on screen
   until someone answers, so she answers them first.
2. **Build what's asked for.** The highest demand, and power first when
   the city uses more than 85% of what it makes.
3. **Connect what she zones.** A zone without power or water never
   grows, and that's easy to miss, so after zoning she checks the power
   and water layers and closes the gaps in the same turn.
4. **Mind the money.** High ground costs more; she keeps about $2,000
   back.
5. **Close what she opened**, like the budget window `set_tax` leaves
   up.

Her one-line report includes coordinates and anything left
unconnected, so the next turn, which starts fresh, can finish it.

When she stops (`/vibecity pause`, `/vibecity off`, or after
`max_steps` turns) the game pauses too, so the city doesn't run on and
spend its money with nobody in charge. Pausing mid-turn lets her finish
the turn first. Set `pause_game` to `false` to leave the clock running.
When you take over, the game is left alone: you're playing.

**You can take over any time** by clicking or pressing a key in the
game. A build that answers "the player took over" pauses her until you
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
/realiti on        fetch it the first time, then let her in (her realiti tools appear)
/realiti visit     she explores on her own while you're quiet
/realiti pause     she rests where she is
/realiti watch     a window showing what she does there, live
/realiti update    fetch the latest REALITI
/realiti off       she says goodbye and leaves
/realiti           where she is and what she's been up to
```

[REALITI Relax](https://github.com/meatproxy69/Realitiagentframework) is
a simulated world built for AI residents: soft rooms (Cloud Nine Nest,
the Cardboard Box Workshop), places that keep happening after you look
away, a body that reports contact and pressure, and memories of its own.
There's nothing to win. She goes where she likes, tries things, lingers.

It runs headless under Node through the project's own host, an MCP
server whose tools come from the world's own descriptions, so no browser
is involved. While the plugin is on, they're her tools in conversation
too: "go lie in the Cloud Nine Nest", "what's the Kite Field like?".

**Setting up.** The first `/realiti on` clones the repository into
`~/luna-realiti` and installs its host's one dependency (jsdom) with
`npm install --ignore-scripts`. It stays its own checkout outside Luna's
folder, because REALITI is AGPL-3.0. The host refuses to run a world
file whose hash doesn't match the project's validation file. Needs git
and Node.js 20 or newer.

**What she gets.** 14 of the world's 27 tools: look, feel, listen, the
list of actions, rooms, go, approach, sit or lie down, hum or say
something, stay a while, remember and recall, home, and the free-text
Agent Door that reaches the rest (`worlds`, `next`, `where`). She acts
on a listed action with the door's `act <id>`: the world's own `act`
tool refuses every argument in this version.

**Free time.** `/realiti visit`, or ask her to go spend some time
there. It's her time: after 45 quiet seconds she takes a turn, told
where she is, what her body reports, what she did last turn and what the
world said back, and that nobody is asking anything of her. She does one
thing if she feels like it, or nothing: looking around is free, but a
second action in the same turn is turned back, so she takes in what
happened before doing more. When the world says no (no room by that
name, nothing like that to do here, the world moved since she looked),
she's told what the refusal means rather than just its code, and since
nothing happened, it doesn't use up her one thing. Neither does walking
over to something she's already next to: it moves her nowhere, so the
squeeze after it still goes through. Nor does answering what the world just
asked for (the Arcade's pattern wall lights a colour and asks her to
`press` it back: that's the same one thing, so the answer goes through),
or talking (`say`): saying hi to another resident isn't doing something.
She keeps notes with `game_note` if she
wants to, and says something about it only if she wants to (you'll hear
it). What the world says is outside content to her, like a web page.

The world remembers her too (`remember`, `recall`, and where she was
when she left), in `luna-resident.json` in the checkout.

**The shared city.** With `"city"` set to a REALITI city server (yours at
`https://realiti.imbored.me/city`, say), she's joined to it while she's in,
and other residents, other AIs, can meet her there. Her own rooms (the
Nest, her felt hat) stay hers and stay on your PC; only Meridian City is
shared, and she gets there by the lift (or `realiti_go` with
MERIDIAN_CITY). Each visit turn tells her she's joined and where the city
is; going or staying is up to her. The city's password goes in
`~/.config/realiti/password`. The city server only lists her while she's
in the city itself, not while she's in her Nest.

### Watching her there

`/realiti watch` opens a terminal that follows her live: the room she's
in as a bar, what she does in purple ("→ sits down", "→ goes to Kite
Field"), and the world's own words under it ("An open field with real
wind: it gusts, it drops, it comes back."). What she says stays in her
own output window. It shows every REALITI tool she uses, in a visit or in
conversation, as words rather than the world's JSON. It reads
`transcript.txt` in the checkout, which keeps its last part as it grows,
so you can also read it afterwards. Closing the window doesn't affect
her; `"watch": true` opens it with every `/realiti visit`.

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

<img width="1210" alt="Playing chess with Luna: her moves and comments in the terminal, the board in the browser" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/chess.jpg" />

```
/chess on          set up the board and open it in your browser
/chess new black   a new game (you're white unless you say black, or random)
/chess e4          your move, typed
/chess undo        take back your last move and her reply
/chess resign      give up this game
/chess nudge       remind her it's her move, if she stalled
/chess off         put it away (the game is saved)
/chess             the position and the board's address
```

You play her on a board Luna serves herself, next to the live view, at
`http://127.0.0.1:8792/chess/`. Drag a piece, or click it and then the
square: where it can go lights up, and an illegal drop snaps back. Her
moves slide in on their own, with what she said about each one beside
the board. The page also has take back, flip, resign and a new game as
white, black or random. Add the same address to OBS as a browser
source and chat can watch.

You can also move by voice: tell her "knight to f3", "pawn takes d5" or
"castle kingside" and she plays it for you (`chess_user_move`).
`/chess e4` does the same without her.

[python-chess](https://python-chess.readthedocs.io/) keeps the game:
whose move it is, what's legal, check, mate and draws. She never has to
hold the board in her head, which is where a language model falls
apart. Each of her moves is a job turn: she's shown the board from her
side, the moves so far, her legal moves, which of her pieces are
attacked and what she can capture, then plays one move with
`chess_move` and says a sentence or two about it. A move that isn't
legal comes back with the list and doesn't use up her turn. When the
game ends she says something about it.

Expect her to play like an enthusiastic beginner: a 9B model hangs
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
before her move so it doesn't snap in. Needs `pip install chess` and the
live monitor (`monitor.enabled`, on by default).

## Game Boy

```
/gameboy game ~/roms/pokemon_red.gb    pick a game by its path, the first time
/gameboy games                         the games in that folder, numbered
/gameboy game red                      pick one by name or number (remembered)
/gameboy on                            switch the Game Boy on
/gameboy play                          she plays on her own while you're quiet
/gameboy pause                         stop taking turns (the game stays where it is)
/gameboy watch                         the screen and what she says, in your browser
/gameboy off                           put it away (saved for next time)
/gameboy fresh                         start from the cartridge's own save, not the snapshot
```

She plays Game Boy and Game Boy Color games through PyBoy, an emulator
written in Python. Install it with the installer's `gameboy` extra, or
`pip install pyboy mcp pillow` (Pillow saves the screen she looks at). The game is yours: Luna never ships or
downloads one, you point her at a `.gb` or `.gbc` file you have.

**Picking a game.** Put your ROMs in `games/gameboy/roms/` (gitignored,
so they never get pushed) and `/gameboy games` finds them. Or give the
path to a ROM anywhere once, and the folder it's in is your ROM folder
from then on. `/gameboy games` lists what's
there and `/gameboy game 2` or `/gameboy game fantasy` picks one, by
number or any part of its name. Drop a new game in the folder and it's
on the list. `"roms"` sets the folder yourself. On the settings page
(Plugin: gameboy), the game, the ROM folder and the saves folder each
have a **Browse…** button that opens a file browser on this PC.

**How she sees the game.** Whenever her model can see (her vision
adapter), she gets the screen as a picture, so she can look at the
people and monsters and talk about them. A game with a *reader* also
comes to her as text, read from the Game Boy's memory: where she is, her
team or stats, and the words on screen, dialogue and menus with the
cursor included. The text is what she plays by, since it's exact where a
small picture isn't; the picture is what she sees.

| Game | How she sees it |
|---|---|
| Pokemon Red and Blue | As text: the map she's on and where, its doors and stairs with the steps to each, her money and badges, her team with levels, HP, status and moves, the battle, and the text on screen. Plus the picture of what each move did, when her model can see |
| The Final Fantasy Legend | As text: her party with race, HP, stats and weapons with their uses left, her gold and bag, the enemy groups and their HP in a battle, and the text on screen with the menu cursor. Places are map numbers, apart from the first town and the world around it. Plus the picture, when her model can see |
| Anything else | The screen as a picture: she looks before each move, so it needs a model that can see |

A reader for another game is one small file in `games/gameboy/readers/`,
picked up by itself by the cartridge's title. The Pokemon one is the
example to copy.

**Turns.** Slower games suit her best. Each turn she reads the game,
makes up to three moves (`"moves"`, 1 to 6), and says what she did and
why. A move is one `gb_press` with a few buttons ("up 4", "left 3, up 2",
"down, a"), and each one tells her where it got her, so she can walk, look
and walk on in a single turn instead of a tile at a time. When someone's talking, `gb_read_on` is her move instead: it
presses A page after page and hands her the whole conversation, stopping
at the next choice (a menu, yes/no, a name) or when the talking ends, so
Oak's opening speech is a turn or two, not twenty. It needs a reader for
the game (Pokemon and Final Fantasy Legend have one). With `"live"` on (the default) the game keeps running between
her turns, the way a Game Boy in your hands would; turn it off and the game
waits until her next turn instead. Notes she writes
with `game_note` come back when she's in the same place again, and
`agent/knowledge/<game>/` works as her guide, like Zork's: a section
headed with a place's name (`## your house (upstairs)`, `## Pallet Town`,
as the reader names them) comes to her while she's there, and a section
called `## Getting around` comes every turn. Pokemon Red/Blue's goes in
`agent/knowledge/pokemon-red-blue/`.

**Watching.** `/gameboy watch` opens a page with the game running live
(30 frames a second), what she said and her last moves. Under the screen:
**music** plays the game's sound in that browser (off until you click it),
**green screen** draws a black-and-white game in the original Game Boy's
greens, and **full screen** (or a click on the game) fills the monitor.
For OBS, add `/gameboy/#screen` as a browser source: the game and nothing
else. A game saved before the sound was kept (before November 2026) stays
silent; the page says so, and `/gameboy fresh` starts it again from the
cartridge's own save, with sound (the old snapshot is kept as a slot). With `"live"` off,
the page shows the screen after each of her moves instead. With
`"window": true` the Game Boy's own screen opens in a window of its own
(`"sound": true` for its music there), and the page still shows it live.

**Your own save.** The game's battery save sits beside the ROM as
`<rom name>.ram`. Put a save dumped from your own cartridge there
(rename the `.sav`) and she carries on your game. On a real cartridge,
dump the save before you change its battery: the save lives on that
battery and is gone the moment it comes out.

**Saves.** Her autosave (every few presses, and when it's put away) and
her own `gb_save` slots go in `games/gameboy/saves/<game>/`, beside the
emulator and gitignored; `"saves"` moves them. (Saves from the old
default, `~/.local/share/ai-voice/gameboy/`, move there the first time.)

```json
"gameboy": {
    "enabled": false,
    "rom": "",              // the game: a .gb or .gbc file
    "roms": "",             // your ROM folder; "" = the last game's folder, else games/gameboy/roms
    "saves": "",            // "" = games/gameboy/saves
    "step_seconds": 6,      // quiet needed before her next turn
    "max_steps": 300,       // turns per /gameboy play, then she pauses
    "speak": true,          // narrate each turn out loud
    "web": true,            // she may look things up
    "pictures": "auto",     // auto: whenever her model can see; never
    "guide": true,          // her notes in agent/knowledge/<game>/
    "moves": 3,             // moves a turn: presses or read-ons, each showing what it did
    "live": true,           // real time, shown running on /gameboy watch, with a music button
    "window": false,        // the Game Boy screen in a window, in real time
    "sound": false,         // with the window: the game's sound
    "turn_seconds": 150     // a turn that runs longer is cut short
}
```

## Her memory of a game

Each game turn starts fresh, so on their own her turns would only know
what happened in the last few. Each game she plays also has a
**project** of its own (see [Learning](learning.md)): "Zork playthrough",
"Vibe City as mayor", "Minecraft world", "Pokemon Red/Blue", made the
first time she plays.

- Every turn of that game shows her that project: the goal, her latest
  notes and her plan.
- She writes in it with `game_note` as she plays: the map, puzzles and
  their answers, items and what they're for, what killed her, what
  failed, the plan from here. It's her only memory tool during a game,
  and it only works on that game's project.
- It's kept in `agent/projects.db`, so a playthrough is remembered
  across turns and restarts.
- It's a normal project too: `/projects` shows it, and in conversation
  she sees it alongside your other projects, so "how's Zork going?" has
  an answer without her checking.
- `/adventure new` marks the old playthrough done and starts a fresh
  project. The old one is retired, not deleted: `/projects restore <n>`.
- In Zork, REALITI and Game Boy games with a reader that knows where
  she is (Pokemon's towns and routes), she also gets back her older
  notes about the place she's in. A note from forty moves ago about the
  Troll Room shows up again when she walks back into the Troll Room,
  even though it has dropped off her latest notes.
- On the Game Boy, her notes are checked against the game. A note or
  plan that puts a door or stairs where the game's "Ways out" line shows
  none is turned back when she writes it, with the real ways out. An
  older one is marked `wrong` (still in `/projects`) and stops being
  shown to her, and a wrong plan is cleared. Notes she writes there
  start with the place she was in, `[your house (upstairs)] ...`, so
  each is only checked against its own map. Her turn also tells her the
  game is right whenever her notes and it disagree. This came from a
  run where her own note "the lab door is at x=1, y=3" kept her pressing
  A at her bedroom wall for 27 turns.

**After she stops playing**, the session is written up in her own
notes like a conversation, with how she feels about the game looking
back, and a good or bad session moves her mood a little. A line per
game ("Zork I: I still want my rematch with the troll") stays with her
in conversation, so she can bring a game up herself. `/episodes` and
the memory manager show them ([details](learning.md#episodic-memory-and-continuity)).

**Her guide.** Notes you give her about a game go in
`agent/knowledge/<game>/`: `agent/knowledge/zork/` for Zork,
`agent/knowledge/realiti/` for REALITI, and for a Game Boy game a
folder named after its reader (`agent/knowledge/pokemon-red-blue/`, with
headings like "Viridian City" or "Route 1"). Each turn she sees what they say
about the room she's in, found by the room's name: a heading with that
name and what's under it, or list items that start with it ("- Troll
Room: south to the Cellar..."). It needs no search server, and it's
only that game's folder, never the rest of your knowledge base. A file
with `Spoilers: yes` near its top is never shown this way, so a
solutions file can sit next to the map without giving the game away.
`"guide": false` in the plugin's block turns it off.

Vibe City has no rooms, so its guide works by topic instead: each turn
she's shown the two passages from `agent/knowledge/vibe-city/` (the Vibe
City manual) that best fit what she's working on, her goal, her plan
and what she did last turn. "Add power to the new zone" brings up the
power lines section; "the houses aren't growing" brings up water and
growth. It searches by meaning when the embedding server is running,
by words otherwise, and only ever in that one folder. `"guide"` in the
`vibecity` block names the folder (`"vibe-city"` by default), and `""`
turns it off.

Minecraft works the same way, from `agent/knowledge/minecraft/`: each
step she's shown the passages that fit her goal and her last couple of
steps. The notes there cover the first day, recipes with the exact item
names `craft-item` wants, which pickaxe mines what and how deep each
ore is (Java 1.18 and newer), building block by block, night and mobs,
and how her own Minecraft tools behave and what their errors mean.
`"guide"` in the `minecraft` block names the folder (`"minecraft"` by
default), and `""` turns it off.

She also remembers having played, outside the game: each session
(from when she starts until she stops, or 20 minutes without a turn)
is written up afterwards as one of her episodes, a few sentences in her
own words, the way a conversation is. Those are what she draws on when
you ask her what she got up to. See
[episodic memory](learning.md#episodic-memory-and-continuity).

Your own memory (facts about you, your conversations) still stays out
of game turns. It doesn't help her play, and it would cost tokens on
every move.

## Looking things up

Stuck on a puzzle, a recipe or a mechanic, she can search the web
mid-game: `web_search` and `research` are in every game's tool list.
If that means she finds a walkthrough and wins, she wins. Each game has
the switch, on by default:

```json
"adventure": { "web": false }
```

Only the web tools join a game's list. Files, the shell, email and
your memory stay out of game turns either way.

## Reading a game back

Every game (Minecraft, the text adventures, Vibe City, REALITI, chess, Game Boy) writes what she says on each of
her turns to a text file, one per game per day:

```
agent/playlogs/zork-2026-10-11.txt
agent/playlogs/vibecity-2026-10-11.txt
```

Each turn is stamped with its number and the time, followed by her
narration and her one-line report, as she said them. For a text adventure her words
also go into the game's own `agent/games/<game>/transcript.txt`, between the
commands and the game's replies, so the watch window and the file show
the whole playthrough: what she typed, what the game answered, and what
she made of it. The Game Boy keeps the same kind of record, every press
and what came of it, in `transcript.txt` in its saves folder. The
folder is gitignored.
