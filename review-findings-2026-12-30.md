# Review: uncommitted changes in ~/ai-voice (2026-12-29/30)

Review only. Nothing was changed, committed or pushed.

## Tests

`timeout 900 python3 -m unittest discover tests`: 2853 ran, 26 failures, 1 error.

These don't look caused by the changes. The same 14 failing files passed on a clean copy of HEAD (git archive, no local data) and failed in the working folder. They fail because Ryan's own settings and data leak into the tests: `config.json` has `room_shadow: false`, the wardrobe tests see Luna's real dress, the sampling test picks up a real table. Pre-existing, but it means the suite can't judge changes on this machine. Failing files: test_launch, test_clothes, test_clothes_words, test_config, test_errors_ui_voice, test_free_time, test_mood_day, test_project_work, test_room_shadow, test_route_picks, test_routing_pane, test_sampling, test_screen_words, test_wardrobe.

## New problems, worst first

### 1. Yes to all runs installs that land where code runs later (tools/shell_risk.py)
Sure, checked with `shell_risk.reason()`. The docs say these still ask. All returned `''`:
- `pip install --user x` (writes to ~/.local)
- `pip install --target ~/.config/foo x`
- `npm install -g x`
- `pip install x` with cwd `~/ai-voice` (changes Luna's own venv). `git pull` in the same folder correctly asks.

### 2. A cd in front gets around the folder check (tools/shell_risk.py)
Sure. `reason()` checks the starting cwd and ignores `cd` on the line. All returned `''`:
- `cd ~/ai-voice && git pull`
- `cd ai-voice; git pull`
- `pushd ~/.config/x && git pull`
- `cd ~/.local/share && git clone https://x/y`

The same gap probably exists for redirects (pre-existing), but it's new for git and installs.

### 3. git clone --template runs without asking
Likely (no real clone was run). `git clone --template=/tmp/t URL` returns `''`. A template's hooks (post-checkout) run during the clone: code not on the line.

### 4. flatpak remote-add no longer asks
Sure. `flatpak remote-add evil http://x` asked before (old regex matched "add") and now doesn't. It adds a software source, which is more than an install. `flatpak update -y` and `brew upgrade` also don't ask.

### 5. STILL_ASKS and docs/files.md promise more than the code does
Sure. The text says the network still asks apart from installs, clone and pull. These run without asking:
- publishing: `npm publish`, `cargo publish`, `gem push`
- changing where packages come from: `pip config set global.index-url http://x`, `npm config set registry http://x`
- running a package off the network: `npx x`, `uvx x`, `pipx run x`

The old rules missed these too. New: the text now promises otherwise, and with installs allowed, the registry change becomes a real supply-chain risk. STILL_ASKS also leaves out `fetch`, which the docs mention.

### 6. Persona/roleplay kept out of ask questions only by a hint (plugins/ask.py)
Fairly sure, from reading. The aroused-mood privacy gate is gone (as asked). What keeps roleplay out now is one line in the tool's `question` description. Nothing checks it, and the `earlier` field also goes to the outside model unchecked.

### 7. Mail: a draft or copied reply goes out on the second try (tools/mail.py)
Intended and documented, flagged because it used to be a hard no. For addresses on `email.no_ask_to` it goes out with no approval window at all. Also, once asked about an email, a different draft-like version to the same recipient within 30 minutes (`ASKED_FOR`) isn't asked about again.

### 8. training/books.py on Windows
Sure, ran it. With two dropped books whose paths have no spaces (Windows doesn't quote those), `shlex.split` eats the backslashes: `C:\Users\r\a.epub` becomes `C:Usersra.epub`. One book works (the `os.path.exists(line)` check). Smaller:
- Two books with the same "Title - Author" name overwrite each other silently.
- A last chapter titled "Cover..." or "Map..." is cut as back matter (`_FRONT.match`).
- .mobi/.azw files inside a dropped folder are skipped silently, not named.

### 9. Small
- `tools/unseen.py refuse` still uses `old.split("\n")`, not `lines_of`, so \r\n files count differently.
- `llm/streaming.py` now keeps up to 19 runner-ups per unsure token: the thought log will grow noticeably.

## Looked fine
- Daily limits reset by day and say nothing was saved (introspect.py, reflect.py).
- Free-time search wording.
- Token odds: n_probs 20, the 0.1% cut, the "how open" view, "more than N" for old turns, introspect still gets the top 2 (`shakiest` slices `[:2]`).
- The long-line approval popup shows the change around a long changed line.
- `lines_of` in code.py.

## Not in the brief
git also shows changes to `mind/mood/show.py` (only removes privacy-rule wording from docstrings) and docs README, controls, development, gestures, plugins, portrait, web.
