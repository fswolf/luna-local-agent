# Luna, the desktop app

The Electron shell around Luna: download, open, point it at your model server.
It's a shell, not a copy of the pages: it starts Luna and shows the pages Luna
already serves (chat, settings, the portrait and the rest) in windows of its own.

## Using it

Open the app. The first time, it sets Luna up in its data folder (a private
Python from uv, then Luna's packages, with a setup window showing each step),
then the Connect page asks where your model server is (llama.cpp, LM Studio,
Ollama: anything OpenAI-compatible). After that it goes straight to the chat.

- **Luna's folder: `Documents/Luna`.** The agent file, moods, the knowledge base,
  memories, the journal, game saves and backups: everything you might open, back
  up or carry to another computer (what a source install keeps in `agent/`).
- **Out of sight:** `~/.local/share/luna` (Linux), `~/Library/Application Support/Luna`
  (Mac), `%LOCALAPPDATA%\Luna` (Windows) hold the code (`app/`, with `config.json`),
  Python and the log.
- **Updates** replace the code. Your settings and the files in `Documents/Luna` are
  yours: a newer starter file (a knowledge guide, the default agent file) only
  replaces one you haven't changed, and nothing you've changed is ever removed.
- **Closing the main window hides it.** Luna keeps running, and its tray icon (Open)
  brings the window back. Exit in Luna's menu or tray (or `/quit`) closes the app.
  With no tray icon, closing the window quits Luna and the app.
- **A Luna you already have:** the installer (`installer/install.sh`, `install.ps1`)
  writes its folder's path into a file called `luna-folder` in the data folder, and
  the app then runs that Luna as it is: its settings, memories and Python, no copy
  and no setup, so the app and `start.sh` are one Luna. The file can be written by
  hand too, or the app started with `--luna-folder=PATH`; the uninstaller removes it.
- **Already running?** If Luna is already up (started from a terminal), the app
  just opens its chat.

Unsigned builds: Windows shows a SmartScreen warning the first time (More info,
then Run anyway); on a Mac, right-click the app and pick Open the first time.
Linux needs PortAudio from the system for the microphone; the setup window
shows the command if it's missing.

## How Luna's windows get here

Luna opens its pages through `web/portrait_window.command()`. Inside the app
the environment has `LUNA_SHELL` (this app's little local API, 127.0.0.1 and a
token), and `command()` hands back `web/shell_window.py` instead of a browser.
That asks the app for a window and lives as long as the window does, so the
rest of Luna treats it like a browser window: still running while it's open,
and stopping it closes the window. Chat, setup and connect share the main
window; the portrait, pose studio, live monitor and others get their own.

## Developing and building

```
cd client
npm install
npm start              # runs the Luna in this project folder, as installed (launch.py --web)
npm run dist           # this platform: Linux AppImage + zip (in dist/)
npm run dist -- --win  # Windows zip;  --mac for a Mac zip (build that one on a Mac)
npm run dist:dir       # unpacked, to try without packing
```

On GitHub (`.github/workflows/release.yml`): push a tag like `v0.1.0` and the
tests run, then Linux, Windows and Mac (Apple and Intel) are built and published
as a release with a SHA256SUMS.txt. The tag sets
the version. `bash client/release.sh v0.8.1` does it in one go: it sets the version in
`package.json`, commits the app's files, pushes and tags. Actions -> release -> Run workflow builds the same without a release.

`build.js` copies the files git tracks (less tests, art sources and
screenshots) into `build/luna`, fetches uv for the target into `build/uv`, and
runs electron-builder. Commit before building: an untracked file isn't shipped.
