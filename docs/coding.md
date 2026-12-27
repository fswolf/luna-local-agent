# Coding with Luna

How the agent works on code: one job followed from start to finish, with
what each piece does and why it's there. The details and every command
are on [Projects](projects.md); this page is the walkthrough.

The short version: a small model left alone with a codebase rewrites
what it doesn't understand, says "done" when it isn't, and makes the same
mistake next week. Each piece below closes one of those gaps, and each
one leans on something that can't be argued with: the project's check,
git, or the language's own tools.

## 1. Point it at a folder

A coding job is a [project](projects.md) with a folder and a check:

```
start a project: site game, goal: a platformer with three levels, each with an exit
/projects folder 1 ~/projects/site-game
/projects check 1 node test.js
```

The **check** is any command that exits cleanly while the work is still
sound: tests, a build, a syntax check. Everything else hangs off it. A
goal that can be checked works best: "three levels, each with an exit,
and `node test.js` passes", not "make it better".

From then on, any chat turn that touches that folder is a **coding
turn**, and the project can also be [worked on while you're
away](projects.md#background-work), one small step at a time.

## 2. The project's notes: AGENTS.md

`AGENTS.md` at the top of the folder is what the project has taught: how
to build and test it, its conventions, and mistakes not to repeat. It's
the same file other coding agents read. Every coding turn and every
background step gets it with its first look at the folder, marked as the
file's words rather than yours, and is asked to keep it current. Edit it
yourself whenever you like.

```markdown
# site game

Test with: node test.js (every level needs an exit test)
Keep game.js one file; levels live in levels/

## Mistakes not to repeat

- renamed jump() to hop(): broke the check (ReferenceError: jump is not defined)
```

## 3. Finding the way around

Grepping blind is how a model ends up editing the wrong function. Four
tools give it a map instead:

| Tool | What it answers |
|------|-----------------|
| `code_outline` | The classes, functions and methods in a file with their lines, or the top level of a whole folder |
| `find_definition` | Where a name is defined |
| `find_references` | Every place a name is used |
| `check_code` | The errors in a file, before anything runs |
| `try_page` | What a web page or game actually does when it runs (below) |

With a language server installed (pyright, typescript-language-server,
rust-analyzer, gopls, clangd and others), the answers come from the
language itself: the real definition, the uses of that one thing and not
of something spelled the same, type errors and misspelled names. And
every file a coding turn writes comes back with the errors the server now
sees in it, so a mistake is caught in the same step. Without one, the
tools fall back to Python's parser, ctags or patterns, and say so, and a file that no longer
parses (JavaScript through `node --check`, say) is still reported with the write.
[The list of servers](projects.md#finding-the-way-around-code).

### Trying a page for real

A web page or game can pass every syntax check and still not work: a
game whose loop never starts doesn't throw an error, it just sits there.
`try_page` opens a page from the project in a headless browser, does a
few steps, and says what happened:

```
try_page  page: game.html
          steps: ["hold ArrowRight 1000", "press Space"]
          watch: ["player.x", "score"]
          expect: ["player.x > 60"]
```

It answers with the errors thrown, console errors, files that didn't
load, each watched value before and after the steps, whether each expect
held, and a before/after screenshot side by side, which the model sees
the same way it sees `look_at_screen` (when the model can take images).
Steps are `hold <key> <ms>`, `press <key>`, `click <#id or x,y>`,
`type <text>` and `wait <ms>`. A page can be a file in the project or
`http://localhost:<port>/` from a dev server. Nothing outside the
machine is loaded: every other request is blocked and listed.

It's an optional extra: run the installer again and pick **browser**
(Python's playwright and its headless Chromium, about 150 MB, the same
on Linux, Windows and macOS). Without it `try_page` isn't offered, and
the tools pane says how to add it. A project can also keep page tests
that run with its check: [Page tests](projects.md#page-tests).

## 4. A plan you can see

For anything over a couple of steps, the model writes its steps down
first, then works through them and ticks each one off. The plan rides in
the prompt until it's finished, so a long job doesn't lose its way, and
you can see where it's got to and redirect it. A project's plan sits on
its card on the Projects page: a click ticks or unticks a step, and
**Clear** throws it away so a new one gets written.

![The site game project on the Projects page: working while you're away with 18 steps left, the check passing, plan 4 of 5. The next step says to deal with what the review found, and the plan shows four levels and the double jump ticked off, with putting the level 3 exit test back still to do](https://luna.imbored.me/assets/images/coding-plan.png)

## 5. Safety nets

- **Checkpoints and undo.** Before a turn's first change in the folder,
  the files are saved as a git checkpoint, without touching your branch
  or your index. *"Undo that"* or `/projects undo 1` takes back what
  that turn changed, and leaves what you changed yourself in the meantime. One
  turn further back each time (30 are kept), and what was there just before an undo is saved too, so nothing
  is lost.
- **No blind overwrites.** A model that has read part of a file, or whose earlier read was
  cut to make room, can't write "the whole file" over the rest. The write is refused, with
  the lines it hasn't seen ([Files](files.md#overwriting-a-file)).
- **The check runs before it answers.** After a turn changes files, the
  check runs. A failure goes back to it to fix, twice at most.
- **Background steps are undone when they break things.** A step that
  turns a passing check into a failing one is rolled back before the next
  one starts, and the log says why. Before it is, the check runs once more
  without the step's changes: if it fails anyway, the step didn't break it,
  so its work is kept and the next step sees the real failure.
- **What it may do without asking.** Every file change and command asks
  first, which on a coding job is a popup for every edit and every test
  run. The **Allowed** tab sets what doesn't: file changes in the folder,
  and plain commands like `node test.js` or `git diff *`. A command that
  chains, redirects or expands never matches a rule, the rules count only
  on your own turns, and they stop counting once a turn has read a web
  page or anything else from outside.

![The Allowed tab of the site game project: file changes in its folder allowed, and the commands node test.js, node --check *, git diff * and git status](https://luna.imbored.me/assets/images/coding-allowed.png)

- **Long turns that don't fall over.** A coding turn can run for fifteen
  rounds. Big tool output is saved to a file with its start and end in the
  prompt, and when the next request wouldn't fit the model's window, the
  oldest results are cut to a few lines with where the rest is kept.

## 6. A second look before "done"

The model that made a change is the worst judge of it: it remembers what
it meant to do, not what the diff does. So once the check passes, a
separate request reads only two things, what was asked and the diff, and
looks for what a good reviewer catches:

- **Cheating:** a test deleted, skipped or weakened, a check switched
  off, an answer hard-coded to pass
- **Missed parts:** something asked for that the change doesn't do
- **Leftovers:** debug prints, commented-out code, TODOs
- **Breakage:** something the change clearly breaks

In the chat, what it finds goes back to the turn once, to fix or to
explain why it's fine. In background work, a project that says it's done
stays active until the problems are dealt with: they go in its log and
the first one becomes the next step. The next review sees what it found
and what the model said about it since, so an answered point isn't raised
again for nothing; if it repeats the same findings anyway, the work is
done and the disagreement goes in the log for you to judge, instead of
looping until the steps run out. Here it caught a skipped test that let
"done" pass the check:

![The site game log: found, marked done but a second look at the whole change found the level 3 exit test skipped with it.skip and a console.log left in update(). Below it the earlier entries: level 3 and the double jump, the decision to keep jump(), and a step undone because renaming jump broke the check](https://luna.imbored.me/assets/images/coding-log.png)

## 7. Learning from the work

- **What worked becomes a recipe.** When a project finishes with its
  check passing, a [recipe](skills.md) is drafted from its goal and log: how
  that kind of job is done, as steps. Recipes ride in the prompt whenever
  a similar job comes up, so it isn't saved on its own. The draft waits on
  the project's card for **Save as recipe** or **Dismiss**.
- **A project that never really ends.** Tick **Keep open** on its card,
  and each "done" finishes a piece of work: reviewed, logged as finished,
  a recipe drafted from that piece, and the project stays active for the
  next one. Only you finish it, with **Done**.
- **A folder of its own.** Tick **Free play** instead and it does what it likes there, with
  plans of its own and no goal or review ([Projects](projects.md#free-play)).
- **Bugs it fixed become examples.** **Collect examples** on the card turns each step that got
  a failing check to pass into a training example, for you to approve
  ([Patches](patches.md#examples-from-a-projects-fixes)).
- **What didn't goes in AGENTS.md.** When a background step is undone for
  breaking the check, what it changed and the error go under *Mistakes not
  to repeat*, so no later step or chat turn in that folder tries it again.

![The finished shop page project with a recipe drafted from it: build a static page from a JSON list, used when asked for a web page that lists things from a data file, four steps, with Dismiss and Save as recipe buttons](https://luna.imbored.me/assets/images/coding-recipe.png)

## Settings

| Setting | Default | What it does |
|---------|---------|--------------|
| `self.work_rounds` | 15 | Tool rounds a coding turn and a background step get |
| `self.work_review` | true | The second look before done |
| `self.work_learning` | true | Recipe drafts and mistakes in AGENTS.md |

The rest of the background work settings are on [Projects](projects.md#settings).
