# Book reader

The `reader` plugin reads your own EPUB books aloud, one paragraph at a
time, through the PC's speakers or through a phone or tablet paired as a
[relay station](stations.md). It's meant for listening: in bed, on
headphones, or for anyone who finds a page hard to read.

The reading runs on its own. The agent starts it when you ask, and that's
all the model does with it: the model never sees the book, the text doesn't
go into memory or the conversation history, and there are no comments or
summaries along the way. (The books in `agent/knowledge/books` are
something else: those are for the agent's own free time.)

## Setting it up

1. Put your books in a folder. Sub-folders are fine (a Calibre library,
   one folder per author, works as it is).
2. In the settings, under **Plugin: reader**, set `library` to that folder
   (the Browse button picks it), and switch the plugin on: `/reader on`,
   or `enabled` so it starts with the agent.

```json
"reader": {
    "enabled": true,
    "library": "/home/you/Books"
}
```

Only `.epub` files are read. `.mobi`, `.azw` and PDFs are skipped, and a
DRM-locked EPUB says it can't be opened.

## Asking for a book

Say or type it the way you'd ask anyone:

- "Read me Dune." From its bookmark, or from the first chapter (front
  matter like the copyright page and the dedication is skipped).
- "Carry on with the book." The last book read, from its bookmark.
- "Read chapter 4 of Gone." "Start Metro 2033 from the beginning."
- "Go back a couple of paragraphs." "Read the whole book."
- "What books do I have by Pratchett?"

When the words could mean two books, you're told which ones and you pick.

It reads to the end of the chapter, says "End of Chapter 4.", and stops,
with the bookmark at the start of the next one. Ask for the whole book to
keep going.

## Where you hear it

The device you asked from:

- **At the PC**, through its speakers. Each paragraph shows in the chat as
  it's read, so you can follow along.
- **On a relay station** (the phone app or a station page), through that
  device. It's sent in short clips that play as they arrive, a few ahead
  of the one playing, so a chapter never has to be made all at once. The
  station shows the paragraph being read.

The voice is the agent's own, as set in the settings (`voice`, `tts.speed`).

## Stopping

Where you hear it is where you stop it.

At the PC:

- The **Stop** button (the chat page's, or the PC's own stop key).
- **Typing** anything. The book stops and your message is answered.
- **Push to talk** or the chat page's **mic** button.
- **Hands-free listening**: with a wake word, saying it stops the book and
  you're heard. Without a wake word the mic waits until the book stops,
  because it would hear the book as you talking.

On a station, its own **Stop** button. The PC's Stop button, mic and push
to talk leave a station's book alone. A station that's switched off or out
of range stops the reading after a minute and a half.

From either, asking for it to stop (or `/reader stop`) works too.

While a station is reading, it can't start another turn until you press
Stop.

## Bookmarks

Each book keeps its own, in `agent/reader.json`: the paragraph you
stopped in, so the start of it is read again when you carry on. On a
station the bookmark follows what the device actually played, not what
was sent ahead.

`/reader` shows what's being read and the last few bookmarks.

## Commands

| Command | Does |
|---|---|
| `/reader` | what's being read, the library folder, recent bookmarks |
| `/reader books [words]` | the books in the library, or those matching the words |
| `/reader read <book>` | read it from its bookmark |
| `/reader read <book> chapter 3` | from a chapter, by number or name |
| `/reader read <book> from the start` | from the first chapter |
| `/reader read <book> whole` | past the end of the chapter, to the end of the book |
| `/reader stop` | stop; the bookmark stays where you got to |

## Books that read oddly

EPUBs vary a lot. A few things it handles:

- Books with no table of contents: a page's first short line ("1",
  "CHAPTER TWO") becomes its chapter name, and a page with no name carries
  on the chapter before it (books split into many files).
- A list-of-contents page isn't read out.
- A drop cap set apart from its word ("M r. Dursley") is joined back.

Chapter numbers count the story's chapters: "chapter 1" is the one called
Chapter 1, or the first chapter after the front matter.
