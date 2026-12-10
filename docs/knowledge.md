# Knowledge

```
> "What port did I put Jellyfin on?"
> "What does the boss in chapter 3 do?"
> "My dishwasher says E24, what does that mean?"
```

Give Luna a folder of your own notes, manuals, PDFs and docs, and the agent
can answer from them, saying which file the answer came from. This is
what's usually called RAG (retrieval-augmented generation): before the model
answers, the passages that match the question are found and handed to
the model, so replies come from your documents instead of guesses.

Questions about Luna itself ("how do I get you to play chess?") don't
need any of this: the manual is built in, these docs, and the model looks
things up in it with `read_manual` ([Tools](tools.md)).

Everything stays on your machine. The files are read where they are,
and the index is a cache next to Luna's other caches.

## Setting it up

There's nothing to set up. The first time Luna starts it makes
`agent/knowledge` (inside Luna's folder) with a short README in it. Put files in there, in
any folders you like, and they're indexed within a few minutes:

```
/knowledge                     what's indexed, and how it's searched
/knowledge add ~/Documents/notes      look in another folder too
/knowledge remove ~/Documents/notes
/knowledge reindex             look again now
/knowledge search jellyfin     try a search yourself, with the scores
```

What gets read:

| Kind | Files |
|------|-------|
| Notes and docs | `.md`, `.txt`, `.rst`, `.org`, `.adoc`, saved web pages (`.html`) |
| Office and PDF | `.docx` (built in), `.pdf` (needs `pip install pypdf`, or `pdftotext` from poppler) |
| Config and code | `.json`, `.yaml`, `.toml`, `.ini`, `.conf`, `.sh`, `.py`, `.js`, `.sql` and the like |
| Data | `.csv`, `.tsv`, `.log` |

Hidden files and folders, `.git`, `node_modules` and virtual
environments. **The file deny list still applies**: a key, a `.env`, a
credentials file or anything in `~/.ssh` is never read, even inside a
knowledge folder. `/knowledge` lists what was skipped and why.

## Where the folder lives

The default is `agent/knowledge` inside Luna's folder, next to
the memory store and Luna's other files, made on first start with a short README
inside. It comes with a starter knowledge base, game guides and the
like, and it's part of the repo: anything you add there is pushed with
it, so keep private notes in a folder of your own (`/knowledge add`).

| System | Default folder | Index (a cache that's rebuilt) |
|--------|----------------|------------------------------|
| Linux | `~/luna-ai/agent/knowledge` | `~/.cache/ai-voice/knowledge.db` (or `$XDG_CACHE_HOME/ai-voice/`) |
| macOS | `~/luna-ai/agent/knowledge` | `~/.cache/ai-voice/knowledge.db` |
| Windows | `luna-ai\agent\knowledge`, wherever you installed Luna | `%LOCALAPPDATA%\ai-voice\knowledge.db` |

A folder written without a full path (`agent/knowledge`) is always
inside Luna's folder, whichever folder Luna was started from.

**You don't have to move anything into it.** If you already keep notes
somewhere, point Luna there instead of copying:

```
/knowledge add ~/Documents/notes          Linux, macOS
/knowledge add ~/Obsidian/Vault           a whole Obsidian vault works as-is
/knowledge add C:\Users\you\Documents\Manuals   Windows
/knowledge remove agent/knowledge         stop using the default
```

That edits `knowledge.folders` in `config.json`, which you can also
write by hand:

```json
"knowledge": { "folders": ["agent/knowledge", "~/Documents/notes", "/mnt/nas/runbooks"] }
```

A folder can be anywhere Luna can read: another drive, a mounted share,
a NAS. Folders outside your home folder still get the name-based
checks (no keys, `.env` files or credentials), though the home-folder
deny list (`~/.ssh`, browser profiles and so on) only means anything
inside home.

**Synced folders.** If a folder is inside something that syncs to the
cloud (Dropbox, a OneDrive-managed Documents folder on Windows, iCloud
"Desktop & Documents" on a Mac), the files themselves are uploaded by
that service, as they would be anyway. Luna never sends them anywhere;
the index stays in the local cache folder above, outside any sync.
Keep the knowledge folder outside synced places if that matters to you.

**Moving or renaming a folder** just means the old one's passages drop
out on the next scan and the new one's come in. Deleting the index file
is always safe: everything is read again.

## How it is used

**On demand.** A `search_docs` tool, which the prompt says to call
when a question is about your setup, your projects or your notes, and
before replying that the answer isn't known. It returns the best passages with
the file and the heading they came from:

```
[1] agent/knowledge/server/jellyfin.md > Ports
Jellyfin runs on port 8096 on the Unraid box at 192.168.0.98.
```

**Without being asked.** When something you say matches a passage
closely enough, the best one or two come along with your turn, the
same way remembered facts do. Ask "is Jellyfin still on 8096?" and the
answer is already in the prompt. `min_score` sets how close is close
enough; raise it if unrelated passages turn up, lower it if relevant
passages are missed.

Both only ever happen in your own turns: stream chat never sees your
documents.

**Knowing what's there.** During idle time the model writes a sentence or two
per file on what it covers, a few files at a time, and again only when a
file changes. A file that already says so, a `Summary: ...` line near its
top, or a folder's own `00-index.md`, `index.md` or `README.md`, is used
as written, with no model call. Ask "what's in your knowledge folder?"
or "what game guides do you have?" and `search_docs` browses instead of
searching:

```
The knowledge folder (66 files; browse a folder by name for more):
- games/ (60 files): folders: hhgg, minecraft, planetfall, starcross, vibe-city, zork...
- manuals/ (1 file): The bash manual: shell syntax, expansions, redirection, built-ins...
```

`games` then lists each game with its index file's own words, and
`games/zork` the files in it. A search can also stay in one folder
("look in my zork notes for the troll"), and then spoiler files count,
since you asked. The summaries never go into the prompt.
They do help the search a little: passages from a file whose summary
fits your question rank a bit higher, so the right file's quieter
passages still reach the model.

**Game guides.** Game turns (Zork, REALITI) don't get `search_docs`.
Instead, a folder named after the game, like `agent/knowledge/zork/`
(or one folder down, `agent/knowledge/games/zork/`), is the guide to it: each turn gets what it says about the current
room. Only that folder is read, and a file with `Spoilers: yes`
near its top is skipped. See [Games](games.md#the-record-of-a-game).

## Meaning, and words

With the embedding server running (`server/llama/start.sh` starts it), the search
works by meaning: "where's my media server" finds the Jellyfin note
without sharing a word with it. With the reranker running as well, the
best matches get a second, closer read.

Without the embedding server, `search_docs` still works by matching
words, and the automatic part waits until the server is back, because
word matches aren't sure enough to bring something in unasked.

Each passage is embedded once and kept: editing a file re-reads just
that file, and switching embedding models re-embeds in the background.

## Settings

```json
"knowledge": {
    "enabled": true,
    "folders": ["agent/knowledge"],
    "auto": true,
    "auto_passages": 2,
    "min_score": 0.55,
    "summaries": true,
    "rescan_minutes": 10
}
```

| Setting | What it does |
|---------|--------------|
| `enabled` | The whole thing |
| `folders` | Where to look. `/knowledge add` and `remove` edit this for you |
| `auto` | Whether matching passages come along unasked |
| `auto_passages` | How many, at most |
| `min_score` | How close (by meaning, 0 to 1) a passage has to be to come along unasked |
| `summaries` | Write what each file covers during idle time, for browsing and a better first pick of file |
| `rescan_minutes` | How often the folders are checked for changes |

The index lives at `~/.cache/ai-voice/knowledge.db`
(`%LOCALAPPDATA%\ai-voice\knowledge.db` on Windows). Delete it any time;
Luna rebuilds it from the files.

**Your documents are treated as yours.** Unlike a web page or an email,
reading them doesn't count as outside content, so don't drop untrusted
downloads in a knowledge folder and expect them to be treated with
suspicion.
