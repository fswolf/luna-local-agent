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
```

**The Projects page** (the menu's *Projects*, under the live monitor, or
*Projects* in the terminal's pages pane) does all of this with buttons:
start a project, edit it, add to its log, mark a note wrong, pause,
finish, drop and restore, and for background work the folder, the check,
how many steps, **Work on it** and **Stop**. It shows how the work is going
as it happens: working on a step now, steps left, the last check passing
or failing with its output, and the git branch.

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
  `/projects undo <n>` puts the files back as they were before that turn,
  and removes files it made. Each undo goes one turn further back (30 are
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
   log what it tried and the next step.
3. **The check runs.** Any command that exits 0 when the work is still
   fine: tests, a build, `node --check game.js`, `python -m py_compile
   *.py`.
4. **Passed:** the step is committed to git. **Failed, after passing
   before:** the step is undone (`git reset --hard`, `git clean -fd`) and
   the log says why, so the next step sees it. Already failing: the change
   is kept to build on.
5. **It stops** when the project is marked done with the check passing
   (done with the check failing is put back to active), after
   `self.work_stuck` (3) steps in a row that changed nothing or broke the
   check, or when its steps run out. The reason shows on screen and in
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
or undone. It isn't offered while the project is working through steps
you gave it with `/projects work`.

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
looks wrong. It catches what crashes, which is what a blank page or a
frozen game usually is. The step is told how to run it itself, and that
it can't open a browser, so it doesn't claim it looked. It needs node
(`sudo dnf install nodejs`).

### The workspace

Inside the project's folder, file changes and commands don't ask: nobody
is there to answer. Everything outside it asks as usual (and with nobody
there, that's a no).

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

The overview of every part that learns from past turns is in
[Learning from past turns](learning.md).
