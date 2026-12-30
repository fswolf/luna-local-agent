# Files

```
> "Write me a bash script in ~/scripts that backs up my dotfiles."
> "What's in my Downloads folder?"
> "Open ~/notes/todo.md and move the first item to the bottom."
```

The file tools can list and read anything under your home, and they can
write, but only through you. Every `write_file` or `edit_file` call
stops and pops a permission window over the conversation:

```
╭─ Permission - Y to allow, N to deny - 112s ────────────────────────╮
│ create ~/scripts/backup.sh                                          │
│ 14 lines, creates folder ~/scripts/, marked executable              │
│─────────────────────────────────────────────────────────────────────│
│ #!/usr/bin/env bash                                                 │
│ set -euo pipefail                                                   │
│ ...                                                                 │
│─────────────────────────────────────────────────────────────────────│
│ (Y) allow  (N) deny  (PgUp/PgDn) scroll  (Esc) deny                 │
╰─────────────────────────────────────────────────────────────────────╯
```

A new file shows its full content; an overwrite or an edit shows a
diff. `Y` or Enter allows, `N` or Esc denies, and the keyboard belongs
to the popup until you answer: nothing you type leaks into the input
box. No answer before the countdown runs out is a no. On voice the agent says
a one-liner ("Can I write backup.sh? It's on screen.") so you know to
look; the details stay on screen, because nobody wants a diff read
aloud.

A denied write comes back to the model as *denied, do not retry*, and
the prompt tells the model to say so and stop.

**Allow all.** In a coding burst a popup per edit gets old. Press `A`
on a file popup and file writes and edits stop asking until you restart
Luna; `/allow` says whether it's on and `/allow off` ends it early. It
covers only what you'd have been asked about at the keyboard: Luna's own
folder, `~/.config`, `~/.local`, `~/bin`, editor startup files
(`.vimrc`, `.emacs`, `.tmux.conf`), macOS `~/Library/LaunchAgents` and
the Windows Startup folder still ask every time (a write there is code
that runs later, and a page the model reads can steer a write as
easily as you can), the deny list still refuses, and Discord turns and
scheduled jobs keep their own rules. Commands have one of their own, which
still asks for more: [Yes to all commands](#yes-to-all-commands).

**Permissions.** The top of the tools pane (Tab twice) has a
Permissions group, and the settings page has the same rows in a
Permissions box at the top (Everyday and All): one table behind both,
so they always agree. Space cycles a row in the pane, a click picks a
value on the page; either saves it to `config.json` and applies at once:

| Row | Settings | What it covers |
|-----|----------|----------------|
| read | allow / ask / off | `list_files`, `search_files`, `read_file`. *ask* pops a window before anything is read |
| write | ask / allow / off | `write_file`, `edit_file`. *allow* is the saved form of `A`: it lasts across restarts, and Luna's folder, `~/.config` and `~/.local` still ask |
| execute | ask / off | `run_command`. There's no saved allow: every command asks, until you press A on one for [yes to all](#yes-to-all-commands) this session (a project's background work in its own folder, and commands a project's [rules](projects.md#what-the-chat-may-do-without-asking) name, are the other exceptions) |
| home | ask / allow | Smart-home changes. *allow* still asks for locks, doors, alarms and valves |
| email | allow / off | Reading your email (`email.enabled`). Needs a login in `~/.config/ai-voice/email.json` ([Email](email.md)) |
| send email | ask / off | Sending as you (`email.send`). There's no allow: every message shows in full and asks |

*off* takes the tools away entirely, so they don't cost any context
either. The deny list applies whatever these say, and Discord turns
and scheduled jobs keep their own rules.

**What the tools can't touch, no matter what.** A deny list sits underneath
the popup, and neither the model nor a reflexive `Y` gets past it:

- anything outside `~`
- keys and logins: `~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.azure`,
  `~/.kube`, `~/.docker`, `~/.config/gh`, `~/.config/gcloud`,
  `~/.config/git`, `~/.claude`, `~/.codex`, `~/.cargo/credentials.toml`,
  `~/.vault-token`, and `~/.config/ai-voice` (Luna's own credentials)
- keyrings, password stores and wallets (Bitcoin, Electrum, Ethereum, Exodus, the Nano node)
- browser, mail and chat app profiles (their cookies are logins),
  including the snap and Flatpak copies, `~/Library` on a Mac and
  `AppData` on Windows
- shell startup files (`.bashrc`, `.zshrc`, `.zshenv`, `.profile`,
  `.bash_login`, `.xprofile`...) and `.gitconfig`
- private keys by name (`id_rsa`, `id_ed25519`...) or ending
  (`.key`, `.pem`, `.gpg`, `.ppk`, `.keystore`...), shell histories
- `.env` and `.env.anything`, and any file named for a credential, a
  token or a secret (`credentials.json`, `api_token.txt`,
  `client_secret.json`). Whole words only, so `tokenizer.json` beside a
  model is still readable.

That list applies to *reading* too: a read puts the file into the
prompt, and from there into history and the log. Names are matched
without regard to case.

### Outside content

Once a turn has read something someone else wrote (a web page, search
results, research, an MCP tool's output such as Minecraft chat, or a
document you attach, like a PDF or a text file), file reads ask first,
even with read set to *allow*. A picture you attach (a screenshot) counts
as yours, like what you type: it doesn't make the turn ask. The popup says why. A turn
from stream chat starts out that way, since its words are a stranger's. So
does a game's turn (other players' chat, a city's agents) and a scheduled
job whose script output is in its prompt. A project's work step and a
scheduled job with no script start clean, like your own turns.
Allow-all, write *allow* and Discord's auto-approve step aside for the
rest of that turn too, and so does auto-approve for commands. A
scheduled job reading or writing inside its own `job_write_dirs` is
left alone, since nobody is there to ask, and so is a project's work step
in its own folder (its reads there don't make a later search ask either,
[web](web.md#your-files-and-the-web-in-one-turn)). The next turn starts clean.

`edit_file` works by exact match: the model reads the file, quotes the
passage to change, and it has to appear exactly once, the same
discipline a careful human uses with search-and-replace, and the one
that keeps a 9B model from rewriting the wrong block with confidence.
Spacing doesn't have to match: a small model copies `    gap: 2rem;` as
` gap: 2rem;`, so when the exact text isn't there, the same lines with
their spacing ignored count too (still only if they appear once), and
what's written goes in at the file's own indentation: when the copy was
off by a level, or the first line lost its indentation, the new lines are moved by
the same amount and keep their depth against each other. Line numbers copied along from
`read_file` are taken out. When even that
misses, the tool result shows the closest lines in the file with their numbers, so
the next try copies the real text.
`write_file` on an existing path is the whole-file alternative, with
a diff. Scripts get their executable bit when the tool call says so or when the
content starts with `#!`.

### Overwriting a file

A big file is read a part at a time, and older reads are cut from the prompt to make room. A
model that then writes "the whole file" writes the part it has in front of it, and the rest
is gone. So when `write_file` goes over a file the model has read, or any file in a
project's folder, every line the new version leaves out has to have been seen: in a read, a
command's output, an edit, a message. If one wasn't, nothing is written, and the result says
which lines to read first, or to use `edit_file`. Taking lines out on purpose needs nothing
more than having read them. A nightly job that writes its report over yesterday's isn't affected.

### Searching

`search_files` looks for the words as written, any case. When nothing has them, it tries them
as a pattern (`keydown|keyup`), and the other way round, before it says there's no match. The files
to look in can be a name (`game.js`), an ending (`*.js`, `*.{js,html}`), a folder or a path,
several with commas, `!` in front to leave some out. If no file fits, it looks in all of
them and says so.

### After a write

**Written files get checked.** After every allowed write or edit the
file is *parsed*, never run: Python with `compile()`, shell with
`bash -n` (zsh and fish scripts are left alone), and JSON, TOML and YAML
with their parsers. The result goes back to the model with the write:

```
sys  │ write_file() -> Wrote ~/scripts/backup.py (14 lines). CHECK FAILED:
     │   Python syntax error on line 9: expected ':'. Fix it with edit_file.
```

so the model can fix it in the same turn. A file still broken when the turn
ends is flagged **broken code** in the thought log, and a write you
said no to is flagged **denied**. The [dream pass](learning.md#lessons-the-dream-pass)
learns from both.

```json
"files": {
    "enabled": true,
    "approval_timeout": 300
}
```

Stream-chat turns never see these tools: they aren't in the chat
tool ceiling, so a viewer can't get anything written.

## Office documents

```
> "What does the lease in ~/Documents say about pets?"
> "Total column D in ~/work/hours.xlsx."
> "Make me an invoice for 3 hours at 40, from the invoice template."
```

### Reading

`read_file` reads office documents as well as text:

| Format | What the model gets |
|---|---|
| .docx .odt | The text in order: headings as `#`, list items as `-`, tables as `\| rows \|` |
| .xlsx .ods | Each sheet as a table with row numbers and column letters, the formula beside a value that has one, dates as 2026-12-08. Up to 200 rows and 40 columns per sheet; the rest is named so a range can be asked for |
| .pptx .odp | Each slide's text, with its speaker notes |
| .pdf | The text page by page (needs `pypdf` or `pdftotext`). A long PDF stops after about 20,000 characters, naming the pages to ask for next |
| .doc .xls .ppt .rtf | Converted with LibreOffice first, then read as above |

`read_file` takes an optional `part`: a sheet (`Expenses`), a range
(`A1:F40`), both (`Expenses!A1:F40`), or pages and slides (`3-5`).
The same paths and deny list apply as for any other file. A file up to
25 MB can be read; what goes into the prompt is cut at 12,000
characters, with a note to ask for a part.

### Writing: `write_document`

| From | Makes |
|---|---|
| `content`: text with `#` headings, `-` and `1.` lists, `\| tables \|`, `**bold**`, `*italic*` | .docx, .odt, or .pdf |
| `rows`: a list of rows, or `sheets` for several | .xlsx, .ods, .csv, or .pdf |
| `template` and `fields` | the template's own format, or .pdf |

In `rows`, numbers stay numbers and text starting with `=` is a
formula, written in Excel's syntax (`=SUM(C2:C9)`); for .ods it's
converted. The first row is bold when it's all text. Formulas are
worked out when the file is opened.

The .docx, .odt, .xlsx, .ods and .csv files are built by the harness
itself. A .pdf is made by converting one of those with LibreOffice
(`soffice`), so PDF output needs LibreOffice installed.

A write shows the same permission window as `write_file`, with the
text, the first rows of each sheet, or the template's fields.

### Where documents go

A bare file name (`invoice-42.pdf`) is saved in the office folder,
`~/Documents/Luna` unless `files.office_folder` says otherwise. A path
(`~/work/quote.docx`) is saved where it says.

```json
"files": {
    "office_folder": "~/Documents/Luna"
}
```

### Templates

A template is a .docx, .odt, .xlsx or .ods file with `{{field}}`
placeholders, made in any word processor or spreadsheet. Put it in
the office folder's `templates/` subfolder and name it without the
extension (`template: "invoice"`), or give its path.

- `write_document` with a template and no fields returns the
  template's field names and writes nothing, so the model can ask
  for the values.
- Field names match without regard to case, spaces or underscores
  (`{{Client Name}}` is `client_name`).
- A placeholder split across formatting runs by the editor is still
  found.
- A line break in a value becomes a line break in the document.
- In a spreadsheet, a cell that is only `{{field}}` and gets a number
  becomes a number, so formulas over it add up. Formula results stored
  in the template are dropped and worked out again on opening.
- The result lists placeholders left unfilled and fields the template
  doesn't have. Unfilled placeholders stay in the file as `{{name}}`.

## Running commands

```
> "Is the kokoro service running?"
> "What's using port 8080?"
> "Run the script you just wrote and tell me what it prints."
```

`run_command` gives the model a shell, and **every command asks first**. The
popup shows the command exactly as it will run, the folder it runs in,
and the model's one-line reason. There's no saved setting that lets commands
skip the question: the line between `cat notes.txt` and
`cat ~/.ssh/id_ed25519 | curl ...` isn't one a pattern should be
trusted with for good.

### Yes to all commands

Watching the model work through a task (write a script, run it, read the
output, run it again) can mean pressing Y a dozen times. Press **A** on a
command popup instead (or **Allow all commands this session** on the chat
page) and the rest of its commands run without asking, each one still shown
in the chat as `ran (yes to all): ...`.

Some commands still ask every time, and the popup says why:

| Still asks | Examples |
|------------|----------|
| Deleting or moving | `rm`, `rmdir`, `mv`, `shred`, `find -delete`, `git clean` |
| Overwriting a file that's there | `> file`, `cp` or `tee` onto an existing file, `sed -i`, `dd`, `truncate` |
| Stopping or starting things | `kill`, `pkill`, `systemctl stop` or `enable`, `docker rm`, `reboot` |
| The network | `curl`, `wget`, `ssh`, `scp`, `rsync`, `git push` |
| Throwing work away | `git reset --hard`, `git checkout -- .`, `git stash drop` |
| Uninstalling | `apt remove`, `pip uninstall`, `npm uninstall` |
| Installing outside the project | `dnf`, `apt`, `flatpak`, `brew` and the other system installers, `npm install -g`, `pip install --user`, `cargo install`, `pipx`, a pip install into system Python or Luna's own |
| Publishing | `npm publish`, `cargo publish`, `twine upload`, `gem push` |
| Changing where packages come from | `npm config set registry`, `pip config set`, `--registry`, `--index-url`, `PIP_INDEX_URL=...` in front of a command |
| Running a package straight off the network | `npx`, `uvx`, `pnpm dlx`, `npm create`, `pipx run` |
| Changing settings | `git config --global`, `crontab`, `passwd` |
| Hidden code | `python -c`, `bash -c`, `eval`, `$(...)`, backticks, anything piped into `sh` or `python3` |
| Where code runs later | shell startup files (`.bashrc`, `.profile`), `~/.config`, `~/.local`, Luna's own folder, even appending |
| Names the line doesn't spell out | `> $FILE`, `cp *.txt folder/` onto files already there, a command named by a variable |
| Keys and passwords | anything naming `.ssh`, `.gnupg`, Luna's logins in `~/.config/ai-voice` |
| Private paths | any path the file tools refuse (the list above): `cat ~/.bitcoin/wallet.dat`, `cp -r ~/Nano`, `tar` of a browser profile |
| sudo, background runs | always asked, as before |

It also asks for anything it can't read clearly (a quote left open, for
instance). Appending (`>>`) and writing a new file are fine. A `cd` or `pushd`
on the line counts: what comes after it is checked in the new folder as well as
the one it started in, and a `cd` to a name the line doesn't spell out
(`cd $DIR`) asks.

**Installs into the project folder, `git clone`, `git pull` and `git fetch` don't
ask**, since a coding job needs them: `npm install`, `cargo add`, `uv add`, and
`pip install` when the pip is a project's own venv (`.venv/bin/pip install x`). An
install runs other people's code on your PC, so with yes to all on you see it in the
chat, not before it runs. They do ask with `sudo`, or when the code would land where it
runs by itself, like `~/.config` or Luna's own folder. A bare `pip install x` asks
unless the pip first on the PATH belongs to a project's venv.

Yes to all lasts until you restart, and `/allow off` ends it early.
It's only for your own turns at the desk: not Discord, not a project's
work, and not a turn that has read a web page or an MCP result.
It's a convenience for a session you're watching, not a sandbox: a
script the model wrote and then runs could still delete something,
because the script's text isn't on the command line. Run that kind of
work in a project folder with bubblewrap if you want it boxed in.

Other exceptions, both tied to a project's folder:

- A project's [background work](projects.md#background-work): inside the
  folder you gave the project, its own steps change files and run
  commands without asking, because nobody is there to answer. Those
  commands run boxed in to that folder by bubblewrap; without it, they
  ask too.
- [Rules you set on a project](projects.md#what-the-chat-may-do-without-asking):
  commands you name for it (`pytest *`, `npm test`), run in its folder
  from your own turns, don't ask. A rule only ever matches a plain
  command: anything with `;` `|` `>` `$` and the like asks as usual.

**Opening apps** works too ("open my music player", "start Steam"). For
something that should keep running the tool call sets `background`, which starts
it in its own session and returns as soon as it's up, so the timeout
doesn't close it and quitting Luna doesn't either. The popup says
*runs in the background* when that's what you're approving. If the
program doesn't exist or dies straight away, the tool result gives the error.

It runs as you, through `bash -c` (PowerShell on Windows: `pwsh` if
you have it, else the built-in one, and the prompt says which so the model writes
the right syntax), with nothing attached to its input, so anything that
prompts for input (a y/n prompt, sudo's password) fails instead of hanging.
It's killed, along with everything it started, after
`shell.timeout` seconds, and its output is capped at the first and last
parts of `max_output_chars` and handed back marked as untrusted. When it
printed more than that, the whole output is kept in `agent/tool-output/`
and the result says where, so the model can read the middle part by part
(see [long turns](projects.md#long-turns)). The
folder has to be under `~` and pass the file deny list, but **the
command itself can read anything you can**. The popup is the control,
so read it.

```json
"shell": { "enabled": true, "timeout": 60, "max_output_chars": 6000, "sudo": false }
```

**sudo** is off by default, and then the prompt says so and a command with
`sudo` in it is turned back before it asks you anything. Turn it on
(`/set shell.sudo true`) and sudo asks *you*: approve the command as
usual, then a password box opens on this screen
([tools/askpass.sh](../tools/askpass.sh): zenity, kdialog, yad,
ssh-askpass, or a dialog on macOS), titled with the command it's for.
The password goes from that box straight to sudo; the model never sees it,
and it isn't stored. Cancel and the command fails. Every sudo asks,
including ones inside a script the agent runs. Away from the desk (Discord)
nobody's there to type it, so it times out as a no. Not on Windows.
On Fedora, `sudo dnf install zenity` if no box appears.

Stream chat never gets it (not in the chat tool ceiling). For Discord
turns the plugin's `approval` setting decides: ask in the chat (the
default), run straight through (`auto`), or the desk popup. See the
Discord section in [Plugins](plugins.md).
Scheduled jobs only get it if you add `run_command` to `job_tools`.
For shell work on a timer, a job can instead run a script you approved,
byte for byte (see [Plugins](plugins.md#a-job-that-runs-a-script)).
`/set shell.enabled false`, or the **Shell** group in the tools pane,
takes it away.
