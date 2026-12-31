# Projects

A project is where a piece of work stands: a goal, a running log of what
was tried and what was found, and the next step. The notes on a
conversation say what happened; a project says where it's up to. It
goes into the prompt every turn until it's done, so tomorrow the model picks up
from the log instead of from nothing.

It's the same scratchpad the games use: every playthrough of Zork, every
Vibe City or Minecraft world is a project too (see
[The record of a game](games.md#the-record-of-a-game)). This page is about using it for
your own work: a website, a script, fixing the Mac audio.

```
Ongoing projects with the user:
#1 Luna's website (goal: a page about Luna in ~/luna-sandbox/site with the banner, the Zork video and the GitHub link) - last touched 20 minutes ago
   tried: embedding the video, opened straight from the disk: YouTube error 153
   found: YouTube won't play an embed from a file:// page; it needs a local web server
   next: add the banner to index.html
Paused projects: #2 build a Zork primer
```

## Starting one

Tell the agent, at the start of the work, what it is and what done looks like:

> "Luna, start a project: Luna's website. Goal: a page about you in
> /home/ryan/luna-sandbox/site/ with the banner, the background, the
> Zork video and the GitHub link. Log what you try and what you find as
> you go, and keep a next step."

The model calls `start_project`, and from then on logs as it works. It can
start one unprompted when a job clearly won't fit in one conversation, but
saying so is the sure way.

## The tools

| Tool | What it does |
|---|---|
| `start_project` | starts tracking a piece of work: a short name and a goal (what done looks like) |
| `update_project` | adds to the log: what was **tried** and how it went, what was **found** (a cause, a fact), a **decision**, the **next** step (replacing the old one), or a new status: `paused` or `done` |
| `project_notes` | the whole log, so already-failed steps aren't suggested again |
| `work_on_project` | has a project worked on in the background, a step at a time (below) |

`start_project` also takes a `folder` and a `check` command, for work on
files.

## What the prompt gets

- Every active project while there are up to `self.projects_in_prompt`
  (3); past that, the ones that match what you said, plus the most
  recently touched.
- For each: the goal, the latest few notes, and the next step.
- Paused ones get a single line, so the model has them listed. Done ones drop
  out.
- At most six are active at once. Past that the tool result asks to finish or
  pause one first.

## Your controls

```
/projects                 the projects, active and paused
/projects show <n>        the whole log, each note numbered
/projects done <n>        finished
/projects pause <n>       set aside; /projects resume <n> brings it back
/projects drop <n>        hidden; /projects dropped lists them, /projects restore <n> brings one back
/projects wrong <note>    a note that's wrong: kept, but never put in the prompt again
/projects right <note>    undoes that
/projects unplan <n>      clears the next step, so the model makes a new one
/projects folder <n> <path>     the folder the work is in (its workspace)
/projects check <n> <command>   the command that says it still works; "off" removes it
/projects role <n> <who>        who to be while working on it; "off" removes it
/projects work <n> [steps]      worked on in the background while you're away
/projects stop <n>              ends that; /projects stop ends it for every project
/projects undo <n>              its files back as they were before the last chat turn changed them
/projects keep <n> [off]        keep it open: "done" finishes a piece of work, not the project
/projects play <n> [off]        free play: the model's own time in that folder, with its own plans
/projects changes <n>           its work steps: what each changed, its commit, the check
/projects collect [<n> | stop]  the bugs its steps fixed, as training examples for you to approve
/projects allow <n> [what]      what the chat may do there without asking; disallow takes it back
```

**The Projects page** (the menu's *Projects*, under the live monitor, or
*Projects* in the terminal's pages pane) does all of this with buttons:
start a project, edit it, pause, finish, drop and restore, and for
background work the folder, the check, how many steps, **Work on it** and
**Stop**. It shows how the work is going as it happens: working on a step
now, steps left, the last check passing or failing with its output, and
the git branch. Its **Logs** tab has each project's history at full width
([below](#what-each-step-changed)): add to its log and mark a note wrong
there; pick the project from the list at the top of that tab.

The memory page's **Projects** tab (`/memory/#projects`) does the
same for the log, and a little more: each project's whole log, a note of
your own added to it (a find, a decision, or the next step), the name,
goal and next step edited, a project started, and a dropped one deleted
for good with its log. A game's project keeps its name ("Zork
playthrough"): the game plugins find their log by it, so a renamed one would
start over.

There's no popup: a project is a work log built from your own
conversation, not an instruction, so it doesn't ask first. You
can see and change all of it. Stored in `agent/projects.db` (gitignored).

## Working on it in the chat

A project with a folder is worked on in the chat too: ask for a change,
and from the turn's first file tool or command in that folder it's a
**coding turn**:

- **The project's notes.** `AGENTS.md` at the top of the folder (the name
  other coding agents read too) holds what the project has taught: how
  to build and test it, its conventions, mistakes not to repeat. It comes
  with the turn's first look in the folder, marked as the file's words
  rather than yours (a cloned repository's `AGENTS.md` was written by
  someone else), and the turn is asked to keep it current. Background work
  steps get it too. Edit it yourself any time.
- **Room to work.** The turn gets the background work's round budget
  (`self.work_rounds`) instead of chat's `tools.max_rounds`.
- **Checked before it answers.** After it changes files, the project's
  check runs. A failing check goes back to it to fix, twice at most; after
  that it says it still fails. Passing or failing, the Projects page shows
  the result.
- **Undo.** Before the turn's first change in the folder, the files are
  saved as a git checkpoint (`refs/luna/checkpoints/`), without a commit on
  your branch or anything added to your index; a folder that isn't a git
  repository becomes one. *"Undo that"* (the `undo_changes` tool) or
  `/projects undo <n>` takes back what that turn changed,
  and removes files it made. What you changed yourself in the meantime, in an
  editor say, stays: a file with both gets only the turn's part taken out, and
  where both are in the same lines the file is left as it is and named. Each undo goes one turn further back (30 are
  kept), and what was there just before an undo is saved under
  `refs/luna/undone/`, so nothing is lost. Files your `.gitignore` leaves
  out aren't saved or touched. Git runs the way background work's does:
  boxed in to the folder where bubblewrap is installed, hooks off.

A turn can work in more than one project's folder; each gets its own
notes, checkpoint and check. A check that fails when the turn has no
rounds left is still run and shown on the Projects page; it just isn't
sent back to be fixed.

Changes in the chat still ask before each write, as anywhere else; only
background work writes in the folder without asking.

## Finding the way around code

Four tools, for any folder of code under `~`:

- `code_outline`: the classes, functions and methods of a file, with
  their line numbers, or the top level of every code file in a folder.
- `find_definition`: where a name is defined.
- `find_references`: every place a name is used.
- `check_code`: the errors in a file as the language sees them, before
  anything is run.

**In a project's folder with a language server installed**, the answers
come from the language itself: the real definition of a name, the uses of
that one thing and not of something else spelled the same, type errors
and misspelled names. And in a coding turn, every file it writes comes
back with the errors the server now sees in it, so a mistake is caught
in the same step. Servers it knows:

| Language | Server (the first one installed is used) |
|----------|------------------------------------------|
| Python | `pyright` (`npm install -g pyright`), `basedpyright`, `pylsp` (`pip install python-lsp-server`), `jedi-language-server` |
| JavaScript, TypeScript | `typescript-language-server` (`npm install -g typescript typescript-language-server`), or TypeScript 7's own (`tsc --lsp`) |
| PHP | `intelephense` (`npm install -g intelephense`), `phpactor` |
| Rust | `rust-analyzer` (`rustup component add rust-analyzer`) |
| Go | `gopls` |
| C, C++ | `clangd` |
| Shell scripts | `bash-language-server` (`npm install -g bash-language-server`) |

A server starts the first time it's needed for a project (a second or
two, longer for a big Rust project) and stops after ten minutes unused.
It's only started for a project's folder: a language server reads the
whole folder, and some run the project's own build scripts
(rust-analyzer) or plugins named in its settings (TypeScript), so it
only runs where you've said work happens.

**Anywhere else, or with no server installed**, the tools work from the
files: Python's own parser for Python, `ctags` for the rest when
universal-ctags is installed, and plain patterns when it isn't (classes
and functions in JavaScript, PHP, Rust, Go, GDScript, C and more). Uses
are then the lines where the word appears, and `check_code` uses what's
there: `pyflakes`, `node --check`, `php -l`, `bash -n`, or a syntax check.
Every answer says which it was.

## Plans

For a task of more than a couple of steps, the model writes its steps
down first (`update_plan`), then does them in order and ticks each off as
it finishes. Every change shows in the chat as the whole checklist. The
plan is in its prompt on every turn until it's finished, so a long task
doesn't lose its way, and you can see where it's got to and redirect it.

In a project's folder, or for a project named, the plan is that
project's: on its card on the Projects page (*plan 2/5* on the row, the
checklist inside, where a click ticks or unticks a step and **Clear**
throws it away so a new one gets written) and in background work's step
prompt, so the steps carry on from one work step to the next. Otherwise
it's the chat's plan (`agent/plan.json`), in the prompt until it's
finished or 12 hours go by without a change.

## What the chat may do without asking

From the chat, every file change and every command asks first. Working on
a project that's a popup for every edit and every test run, so a project
with a folder can have rules: on its card's **Allowed** tab, or

```
/projects allow <n> writes          file changes in its folder don't ask
/projects allow <n> pytest *        this command, with any arguments, doesn't ask
/projects allow <n> npm test        exactly this command doesn't ask
/projects allow <n>                 what it allows now
/projects disallow <n> writes       asks again (or a command, or all)
```

`pytest` is exactly that command; `pytest *` is `pytest` with any
arguments. A `*` rule trusts every argument (`git diff *` lets through
`git diff --output=somewhere`), so for anything that can write a file,
an exact command is the safer rule. A command with anything that chains, redirects, substitutes or
expands (`;` `&` `|` `>` `<` `$` `` ` `` `*` `~` and the like) never matches a
rule, so `pytest; rm -rf ~` asks like any other. File changes in its
`.git` folder, and in the places a file is code that runs later
(`~/.config`, `~/.local`...), still ask.

The rules count only on your own turns (not Discord, a scheduled job,
stream chat or someone else talking), only in that project's folder, and
never once the turn has read a web page, a search result or an MCP tool's
output: someone else's text can write a command as easily as you can. A
command a rule lets through runs boxed in to the folder when bubblewrap is
installed, like background work, and each one still shows in the
conversation (*ran without asking...*). Only you set rules: no tool
changes them.

## Long turns

A coding turn can run for fifteen rounds, and every file it read and every
command's output goes back to the model with each new request. Two things
keep that inside the model's window:

- **Big output is kept, not sent.** A tool result bigger than about a
  seventh of the window is saved whole in `agent/tool-output/` (the newest
  60 files, a week at most), and the prompt gets its start, its end and
  where the rest is. `read_file` reads it a part at a time (`part`: lines
  like `200-400`), as it does any big text file, and `search_files`
  searches it. A command that prints more than `shell.max_output_chars`
  is kept the same way.
- **Older results make room.** When a turn's next request wouldn't fit the
  window (less the room for the reply), its oldest tool results are cut
  to a few lines, each with where its whole text was saved, and big
  arguments it wrote in its own calls (a whole file into `write_file`)
  are swapped for a note of their size. The newest two rounds are never
  cut. The conversation says when this happens.

Between turns the conversation itself is kept to size as always: older
turns are summarised and folded away (`/context` shows the numbers).

## A second look before done

The model that made a change is the worst judge of it: it remembers what it
meant to do, not what the diff does. So before it's called done, a separate
request reads only what was asked and the diff, and looks for what a good
reviewer catches: a test deleted, skipped or weakened, a check switched
off or an answer hard-coded to pass; part of what was asked not done;
debug prints, commented-out code and TODOs left behind; something the
change clearly breaks.

- **In the chat**, once a coding turn's checks pass, its change since the
  turn's checkpoint is reviewed against what you asked, once a turn. What
  the review finds goes back to the turn to fix, or to explain in its
  answer why it isn't a problem, and the conversation says a review found
  something.
- **In background work**, when a step marks the project done and the
  check passes, the whole of the work since it started is reviewed against
  the goal. Problems found keep it active, go in its log, and become its
  next step. When it says done again, the review is shown what it found
  last time and what the model said about it since. Findings it only
  repeats don't hold the work back a second time: it's marked done and a
  note in its log says what the review still thinks, for you to check.

A change too big for the review to read whole (`mind/review.py`,
12000 characters) is cut between files, or between a big file's hunks,
never mid-line, and the review is told which files it isn't shown and
that they're complete: a diff cut mid-tag reads to a smaller model as a
broken file.

A turn with no checkpoint (no git) isn't reviewed: there's no diff to read.
`self.work_review` false turns it off.

## Learning from the work

- **What worked.** When a project is finished with its check passing (by
  background work, in the chat, or with **Done** on its card), a recipe is
  drafted from its goal and log: how that kind of job is done, as steps. A
  recipe rides in the prompt whenever a similar job comes up, so it isn't
  saved on its own: the draft waits on the project's card, with **Save as
  recipe** and **Dismiss**, and the chat says one is there. A project with
  no check isn't drafted from: nothing says the work was right.
- **What didn't.** When a background step is undone because it broke a
  check that passed before, what it changed and the error go into the
  project's `AGENTS.md`, under *Mistakes not to repeat* (the newest 15),
  so every later step and chat turn in that folder reads it. The change is
  read from the diff (the file, the function, the line before and after), not from
  what the step said about itself. A step that was interrupted leaves none:
  half a change says nothing.
- **The fixes themselves** can become training examples: [Collect
  examples](#collecting-examples-from-the-work).

`self.work_learning` false turns both off.

## Keeping a project open

Some projects never really end: a website you keep adding pages to, a
game that keeps getting levels, a sandbox. Tick **Keep open** on its card
(or `/projects keep <n>`, and `/projects keep <n> off` to undo it), and
the agent's "done" finishes a piece of work instead of the project:

- the piece is [reviewed](#a-second-look-before-done) like any done, and
  what the review finds keeps it going
- the log gets a **finished** entry, the piece's plan is cleared so the
  next piece writes its own, and the next step it gave is kept as where
  the next piece starts
- a recipe is drafted from that piece's part of the log (the entries since
  the finished one before it)
- a `/projects work` run stops there, and the project stays active: on
  the list, in the prompt, and on offer to free time

That holds whoever says done: background work, free time or a chat turn.
Only you finish a kept-open project: **Done** on its card, or
`/projects done <n>`.

## Free play

Free play makes a project the model's own: a folder where it can write and run
whatever it likes, with nothing it has to finish. Tick **Free play** on its card, or
`/projects play <n>` (`/projects play <n> off` undoes it). It needs a folder.

A normal work step is told the goal, the plan, the next step and what the last review
found, and "work on something you feel like" as a goal turns into polishing one script for
days. A free play step gets no goal, no "do this first" and no review. It's told that it's
free time and nobody is waiting on anything, that the folder is its own, and what's in it.

**What it makes can be bigger than one sitting.** What it leaves itself is there next time:

| | |
|---|---|
| Its notes | what it tried, found and decided there, the newest 12 |
| Its own plan | with what's ticked off. It can go on with it, change it or leave it |
| What it wanted to do next | a reminder, not an order |

The plan goes when every step is ticked, and both go when it says it's done with them. Until
then they stay, even through days of something else. They show on the project's card and in
the chat, so you can ask what it's been making, and in the
[free-time menu](learning.md#free-time-what-the-model-picks), so it can pick up where it was.

If it has a [role](#a-role), that's in there too. A next step you set (the Edit form, or a
"next" note on the Logs tab) reaches it as a note from you, once.

Everything else is the same step: boxed in to the folder and committed to git. With a check
command, a change that breaks it is taken back, and the next visit is told so and shown what
the change was.

**The work isn't lost.** The plan and next step the project had are put aside when you turn
free play on, and come back when you turn it off. What it was up to in free play is put
aside then, and is there again when you turn it back on.

It goes best with [free time](#in-free-time).

## Collecting examples from the work

When background work gets a failing check to pass, that's a bug really fixed, with the proof
in the project's history. **Collect examples** on the project's card, or
`/projects collect <n>`, turns those into examples for a [patch](patches.md#examples-from-a-projects-fixes).
The number on the button is how many haven't been collected yet. `/projects collect` on its own lists
the projects that have some and how far a run is, `/projects collect stop` ends it.
The work is done on a copy: the project's own folder is only read.

## Background work

A project with a folder can be worked on while you're away, a small step
at a time, for as many steps as you give it:

```
/projects folder 3 ~/luna-sandbox/site
/projects check 3 node --check game.js
/projects work 3 30
```

Or ask in chat ("work on the site game while I'm out: turn it into a
platformer with three levels, check it with node --check game.js") and
the agent calls `work_on_project`.

Once nothing has been said or typed for `self.work_idle_seconds` (2
minutes), the worker (`mind/worker.py`) runs one step at a time:

1. **A fresh, short prompt.** The goal, the folder, the check command and
   how it went last time, the project's last few notes and planned next
   step, the files in the folder and what has changed since the work
   started. No chat history, so step 40 gets the same small, focused
   prompt as step 1. That is what keeps a small model on track, the same
   way the game loops do. If the project has a **role**, it comes right after
   the goal (see below).
2. **One turn** with the file tools, `search_files`, `run_command` and
   `update_project`, up to `self.work_rounds` tool rounds. The step is
   told to read before it changes anything, keep what already works, and
   log what it tried and the next step. A next step you set (the Edit form,
   a "next" note on the Logs tab), or one the harness set (a failing test to
   fix, what a review found), comes before its own plan: the step is told to
   do it first and rewrite the plan if it no longer fits. Once the step sets
   its own next step, its plan leads again. A step that ends without writing anything
   down (out of tool rounds or time, usually) gets a note written for it:
   the end of its last thought that led to a tool call (a final round with
   no call is where a small model drifts off topic, so it's left out) and
   the last few things it did ("Ended
   before writing notes. Last thought: ... Last did: read_file(game.js)"),
   so the next step picks up where it got to instead of starting over.
3. **The check runs.** Any command that exits 0 when the work is still
   fine: tests, a build, `node --check game.js`, `python -m py_compile
   *.py`.
4. **Passed:** the step is committed to git. **Failed, after passing
   before:** the step's changes are set aside and the check runs again
   without them. If it passes then, the step broke it and is undone, and
   the log says why, so the next step sees it. If it still fails, the step
   didn't break it (the last pass was stale: a page test that was skipped
   then runs now, or something outside the folder changed), so its changes
   are kept and the next step is shown the failure. When a step is undone, the next
   step is shown what its change was (the diff, cut to a few thousand
   characters) and why the check failed, so it can do it differently
   instead of trying the same thing again; after that step it's dropped. Already failing: the
   change is kept to build on. A step that changed no files is never undone.
   A step that adds or changes tests (a `tests/` folder, `test_*.py`,
   `*.test.js`, `tests/pages.json`...) and fails only on those is kept too:
   the check runs once more with the tests as they were, and if those still
   pass, the new test caught a real bug. The fix that came with it stays, the
   failing test becomes the next step, and the log says so. A new page test
   written so it can never run (a step try_page has no word for, like
   `release Space`) is kept too, but then the test is next, not the code.
   Breaking a test that was already there, or the check's own script, is
   still undone.
   A stuck step is offered help from outside, both ways side by side and
   neither ordered: look it up (`web_search`, then `read_page` on the best
   result) or, when [asking](ask.md) is set up, ask a bigger model (up to
   three questions a step). The log says which it was offered, and why the
   ask wasn't there when it wasn't.
5. **It stops** when the project is marked done with the check passing
   (done with the check failing is put back to active), after
   `self.work_stuck` (3) steps in a row that got nowhere, or when its steps
   run out. A step got somewhere when it changed a file or finished a step of the
   plan. Notes alone don't count, and the next step is told so. If none of those stuck steps searched
   or asked, help is there and it has steps left, it gets one more step first, told plainly that
   it's the last before the work stops and to look for help before changing
   more code. The reason shows on screen and in
   the hello when you're back.

Typing or talking cuts the running step off; you come first. The work
picks up again once you've been quiet for `self.work_idle_seconds`.

**Without a check command** nothing is caught or undone: every step is
committed as it is. Give it one, even a simple one.

### In free time

One project can be set aside for the agent's own free time:
`self.free_time_project` (its number or name, on the settings page). Give
it a folder and an open goal ("make something you feel like in the
sandbox"), and `make` joins the free-time choices
([Learning](learning.md#free-time-what-the-model-picks)). Each time it's picked, the project
gets exactly one work step, the same step as above: checked, committed
or undone. The step is told why it was picked, in the model's own words, so
wanting to build something can lead to building that. A free-time step that ends on a
chat reply without writing its notes is sent back once, with its tools: nobody reads a
reply there, and the next step starts from the notes. It isn't offered while the
project is working through steps you gave it with `/projects work`. For a folder that's
just the model's to play in, tick **Free play** on it ([above](#free-play)): plans of its
own, and no goal or review. To keep a goal, tick **Keep open** ([above](#keeping-a-project-open))
so that finishing something doesn't take it off the free-time menu.

### A role

A project can have a role: a line or two on who to be while working on
it. Set it on the Projects page (in *New project* or the *Edit* tab), with
`/projects role <n> <who>`, or by asking in chat (`start_project` and
`work_on_project` take a `role`).

```
/projects role 4 a game designer who cares how the jumps feel, keeps the art cute and purple, and makes small playable changes
```

It's added to each work step's prompt, under the goal: "Your role on this
project: ... Work, decide and write your notes the way that role would.
You're still yourself." The persona stays in the system prompt, so it's
still Luna doing the work, with a different hat on: a game designer on the
site game, a careful reverse engineer writing down every address, a
cautious sysadmin on a server job. The role steers the choices a step makes
on its own (what to add, what to leave alone, how to name things), and the
notes and commit messages come out in the role's voice instead of the chat
voice. Chat is untouched: the role isn't in the chat prompt's project list, only in work steps. Up to 600 characters.

### The web check

For a website or a browser game, set the check to just `web`. It's
built into Luna (`mind/checks/web.js`, run with node), so there's no
script to write per project, and it sits read-only inside the box, so a
step can't edit it to make itself pass. For every `.html` page in the
folder it:

- checks that every local file the page links to exists, and every
  `#link` has its target;
- runs the page's scripts in order in a stand-in browser (the page's
  elements, a canvas that draws nothing, timers and animation frames on
  a fast clock);
- plays it for four seconds of frames, pressing arrow keys, space, WASD
  and Enter and clicking the middle;
- fails on any error on the way, like a name that isn't defined or a
  missing element, with the file and line, and on an `onclick` that calls
  a function that doesn't exist.

It can't see what's drawn, so it won't notice a game that runs but
looks wrong. It catches what crashes, which is what a blank page usually
is. It needs node (`sudo dnf install nodejs`).

### Page tests

What crashes isn't everything: a game whose loop never starts throws
nothing and just sits there. With the **browser** extra installed
([try_page](coding.md#trying-a-page-for-real)), a project can keep page
tests in `tests/pages.json`, and they run in a real headless browser
after the check command, whatever the check is:

```json
[
  {"page": "game.html", "steps": ["hold ArrowRight 1000"], "expect": ["player.x > 60"]},
  {"page": "index.html"}
]
```

A page passes when nothing is thrown, no console error shows, every
file it links loads, every step runs and every expect is true; a page
with only `"page"` just has to load cleanly. A failure fails the check,
with what went wrong; the last line sums it up with the first thing that
went wrong on each failing page (`page tests: 1 of 2 failed: game.html
(player.x > 60: NO)`; a step that couldn't run is named before the expects
after it), and that's the line the card
and the work log show as the last check. Requests off the machine are blocked and listed,
but don't fail it. A work step is told it can add tests here, and to use
`try_page` itself; without the extra, the tests are skipped with a note
saying how to add it, and the step is told it can't open a browser, so
it doesn't claim it looked.

### The workspace

Inside the project's folder, file changes and commands don't ask: nobody
is there to answer. Outside it, nothing happens: reading or changing a file
there, a command that can't run boxed in to the folder, a web search after
something outside was read. Nothing pops up either, since nobody is there
to answer it. It's refused on the spot, the step is told why and what to
do instead ("it's outside your project folder; work with the files inside
it"), and the log says what was refused. A relative path in a step
(`tests/pages.json`) means the project's folder.

- The folder has to be under `~`, not `~` itself, not overlapping the
  harness's own folder, and not `~/.config`, `~/.local`, `~/bin` or the
  other places where a file is code that runs later.
- Commands run boxed in with **bubblewrap** (`bwrap`, Linux): the system
  is read-only, the home folder is empty except the workspace, `/tmp` is
  its own, and nothing in `/run` is reachable but name lookup. The
  network is on, so installing packages and reading docs work. Tools
  installed under `~` (`~/.local/bin`, a venv in `~`, `~/.cargo`) aren't
  there; system-wide ones are. Fedora: `sudo dnf install bubblewrap` if
  it's missing.
- Without bubblewrap, commands ask like any other, and the check command
  runs unboxed. File changes in the folder still don't ask. See
  [Platforms](#platforms) below.
- `.git/config` and `.git/hooks` can't be written by the file tools, and
  a step that changes them with a command has them put back.

### Platforms

Bubblewrap is a small Linux tool that runs a command in a box built from
Linux namespaces: the command sees only the folders it's given, has its
own `/tmp`, and can't see other processes. It needs no root and costs
nothing noticeable. Flatpak uses it for its apps, so most desktop Linux
systems have it already. The harness checks for it the first time a
workspace command runs, and logs what it found.

| System | Commands in the workspace |
|---|---|
| Linux with bubblewrap | Boxed in, no asking. `which bwrap` to check; `sudo dnf install bubblewrap`, `sudo apt install bubblewrap` or `sudo pacman -S bubblewrap` if it's missing |
| Linux without it, or where it can't make its box (some containers, user namespaces switched off) | Ask, like any command. With nobody there that's a no, so steps are limited to file changes |
| macOS | Ask. macOS has its own sandbox (`sandbox-exec`) that could do the same job; it isn't wired in yet |
| Windows | Ask. Windows has no simple built-in equivalent. Run Luna inside WSL (Windows Subsystem for Linux) instead and install bubblewrap there: it's Linux, so you get the same box |

On every system, file changes inside the workspace don't ask, and the
check command runs: it's a command you chose. Without the box, a check
like `npm test` runs code the step wrote, unboxed, so on those systems
pick a check that only reads (`node --check`, `python -m py_compile`), or
watch the first few steps.

### Git

- A folder that is already a git repository gets a branch of its own,
  `work/project-<n>`. Uncommitted changes there are committed on that
  branch first, so your own branch is left as it was. Review with
  `git log work/project-<n>`, and merge it when you're happy.
- A folder that isn't a repository becomes one, on that branch.
- If you switch the folder to another branch with uncommitted changes,
  the work stops and says so, rather than touching them.
- Without git, steps still run and are checked; nothing is committed or
  undone.

### What each step changed

Every background step is written down. The Projects page's **Logs** tab
shows them, project by project: pick one from the list at the top (every
project with a history, and **Asks**, below), and its history fills the page,
newest first. `#logs/<n>` on the page's address goes straight there.

Each step is a dot: green when it was committed, amber when it was kept with
the check failing, red when it was undone, grey when it changed no files and
only wrote notes. It shows what it says it did, its commit, `+added −removed
in n files` with the files listed underneath, how many tool calls it made
and how long it took, the check after it, and the review when a second look
ran. A step that was undone still shows what it had changed before it was
put back. The notes the model wrote while the step ran (tried, found,
decided) are with it, under **Written down during this step**; notes from a
chat turn or your own stand on their own between the steps. **All**,
**Steps**, **Notes**, **Asks** and **Problems** (undone, check failed, a
review that found something, an error) narrow it down, and the search box
looks through what the steps said, their files, checks, reviews, asks and
notes. A note of your own goes in at the top, and **Wrong** on a note keeps
it but never shows it on a turn again (**Right** puts it back).

**Asks** has every question sent to a bigger model, from chat or from a
work step, and every web lookup a work step made, newest first: who asked and
why, the question and the answer, and the project it came from, which opens
that project's log. The list at the top has the full **Asks**, your chat's questions
included; the **Asks** button inside a project shows only that project's. A chat turn's
question is also on the turn itself, in the [thought viewer](reasoning.md#reading-it). A lookup keeps the search or the page, and only what the
step went on to use: the lines of the result that turn up again in the code
it wrote afterwards or in what it thought after reading it. An idea it took and rewrote in its own
words can't be traced, so that one shows the search alone.

Under each step, **How it was worked out** opens the step a round at a
time: what the model was thinking (when it thinks), what it said, each tool
it called with its arguments, and what came back, then the answer it ended
on. A question it put to a bigger model (`/ask auto on`, see
[Asking a bigger model](ask.md)) shows in the step too: why it asked, what
it asked and the answer, and so does a web lookup, with what it used. `/projects changes <n>` prints the same in the terminal; the
Logs tab shows all a project keeps (its last 300 steps), the terminal 100.

### Sizing it to the model

| Model | Try |
|---|---|
| small (7-14B) | `self.work_rounds` 8 to 12, a narrow goal, a check that runs fast |
| mid (20-35B) | the defaults |
| large (64B+), long jobs (decompiling, a big refactor) | `self.work_rounds` 25 to 40, `self.work_step_minutes` 30, more steps |

A goal it can be checked against works best: "three levels, each with an
exit; the check is `node test.js`", not "make it better".

## Getting work done with a small model

A project fixes forgetting: re-trying the fix that already failed,
losing the plan between sessions. It doesn't make a small model better at
the work itself. On a 9B, the biggest problem with a multi-step job is
a reply saying a file was changed without a tool call (the thought
log flags it: "promised a tool"). What helps:

- **One change per message.** "Add the banner to index.html", not "add
  the banner and the background and fix the footer".
- **Ask for a read first.** "Read style.css, then fix the footer
  bullets." Edits are far more reliable right after the exact
  text is in the context.
- **Name the file and the thing.** "Add luna-itch-banner-1300x372.png to
  index.html" worked first time where "add the banner" didn't.
- **Check, and say so.** "You didn't change the file" gets the model to do it.
  `adaptive.follow_through` catches some of these on its own.
- **Keep the log honest.** If a note in `/projects show` is wrong, mark
  it `wrong`, or later steps will keep building on it.

In the games a loop drives one move per turn, which is what keeps a
small model on track. For your own projects you're the loop, one step
at a time, or [background work](#background-work) is.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `self.projects` | `true` | Projects on or off (the three tools come and go with it) |
| `self.projects_in_prompt` | `3` | Most projects in the prompt at once |
| `self.work_steps` | `20` | Steps a project gets from `/projects work <n>` with no number |
| `self.work_rounds` | `15` | Tool rounds in one background step |
| `self.work_idle_seconds` | `120` | Quiet time before background work starts |
| `self.work_stuck` | `3` | Steps in a row that get nowhere before the work stops |
| `self.work_check_timeout` | `300` | Seconds the check command may run |
| `self.work_step_minutes` | `15` | Longest one step may run |
| `self.work_review` | `true` | [A second look](#a-second-look-before-done) at a change before a coding turn answers and before background work is marked done |
| `self.work_learning` | `true` | [Learning from the work](#learning-from-the-work): recipe drafts from finished projects, undone steps into `AGENTS.md` |

The overview of every part that learns from past turns is in
[Learning from past turns](learning.md).
