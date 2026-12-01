# Projects

A project is where a piece of work stands: a goal, a running log of what
was tried and what was found, and the next step. Her notes on a
conversation say what happened; a project says where it's up to. It
rides in her prompt every turn until it's done, so tomorrow she picks up
from the log instead of from nothing.

It's the same scratchpad her games use: every playthrough of Zork, every
Vibe City or Minecraft world is a project too (see
[Her memory of a game](games.md#her-memory-of-a-game)). This page is about using it for
your own work: a website, a script, fixing the Mac audio.

```
Ongoing projects with the user:
#1 Luna's website (goal: a page about her in ~/luna-sandbox/site with the banner, the Zork video and the GitHub link) - last touched 20 minutes ago
   tried: embedding the video, opened straight from the disk: YouTube error 153
   found: YouTube won't play an embed from a file:// page; it needs a local web server
   next: add the banner to index.html
Paused projects: #2 build a Zork primer
```

## Starting one

Tell her, at the start of the work, what it is and what done looks like:

> "Luna, start a project: Luna's website. Goal: a page about you in
> /home/ryan/luna-sandbox/site/ with the banner, the background, the
> Zork video and the GitHub link. Log what you try and what you find as
> you go, and keep a next step."

She calls `start_project`, and from then on logs as she works. She can
start one herself when a job clearly won't fit in one conversation, but
saying so is the sure way.

## Her tools

| Tool | What it does |
|---|---|
| `start_project` | starts tracking a piece of work: a short name and a goal (what done looks like) |
| `update_project` | adds to the log: what was **tried** and how it went, what was **found** (a cause, a fact), a **decision**, the **next** step (replacing the old one), or a new status: `paused` or `done` |
| `project_notes` | the whole log, so she doesn't suggest what already failed |

## What she sees

- Every active project while there are up to `self.projects_in_prompt`
  (3); past that, the ones that match what you said, plus the most
  recently touched.
- For each: the goal, the latest few notes, and the next step.
- Paused ones get a single line, so she knows they exist. Done ones drop
  out.
- At most six are active at once. Past that she's asked to finish or
  pause one first.

## Your controls

```
/projects                 her projects, active and paused
/projects show <n>        the whole log, each note numbered
/projects done <n>        finished
/projects pause <n>       set aside; /projects resume <n> brings it back
/projects drop <n>        hidden; /projects dropped lists them, /projects restore <n> brings one back
/projects wrong <note>    a note that's wrong: kept, but never shown to her again
/projects right <note>    undoes that
/projects unplan <n>      clears her next step, so she makes a new one
```

The memory page's **Her projects** tab (`/memory/#projects`) does all of
this with buttons, and a little more: each project's whole log, a note of
your own added to it (a find, a decision, or her next step), the name,
goal and next step edited, a project started, and a dropped one deleted
for good with its log. A game's project keeps its name ("Zork
playthrough"): her games find their log by it, so a renamed one would
start over.

There's no popup: a project is a work log built from your own
conversation, not an instruction to her, so it doesn't ask first. You
can see and change all of it. Stored in `agent/projects.db` (gitignored).

## Getting work done with a small model

A project fixes forgetting: re-trying the fix that already failed,
losing the plan between sessions. It doesn't make a small model better at
the work itself. On a 9B, the biggest problem with a multi-step job is
her saying she changed a file without calling the tool (the thought
log flags it: "promised a tool"). What helps:

- **One change per message.** "Add the banner to index.html", not "add
  the banner and the background and fix the footer".
- **Have her read it first.** "Read style.css, then fix the footer
  bullets." She edits far more reliably right after seeing the exact
  text.
- **Name the file and the thing.** "Add luna-itch-banner-1300x372.png to
  index.html" worked first time where "add the banner" didn't.
- **Check, and say so.** "You didn't change the file" gets her to do it.
  `adaptive.follow_through` catches some of these on its own.
- **Keep the log honest.** If a note in `/projects show` is wrong, mark
  it `wrong`, or she'll keep building on it.

In her games a loop drives her one move per turn, which is what keeps a
small model on track. For your own projects you're the loop, one step
at a time.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `self.projects` | `true` | Projects on or off (her three tools come and go with it) |
| `self.projects_in_prompt` | `3` | Most projects in her prompt at once |

The overview of everything she learns from herself is in
[Learning from herself](learning.md).
