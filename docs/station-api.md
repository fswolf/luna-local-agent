# Station API

How a station app talks to Luna's station server (`web/station.py`). The
Android app uses it, and the desktop client will too. Everything is HTTPS on
the station port (8793 by default), home network only, and every call below
needs a paired device: the `luna_station` cookie from pairing, or the token
sent the same way.

## GET /info

What this Luna can do, so the app only shows what works. Ask once after
connecting, and again after reconnecting (the PC may have changed models).

```json
{
  "api": 5,
  "features": ["attachments", "camera", "chat"],
  "camera": {"presence": true, "look": true},
  "chat": true,
  "max_typed": 2000,
  "attachments": {
    "max_files": 1,
    "images": {"types": ["image/jpeg", "image/png", "image/webp"],
               "max_bytes": 10485760, "can_see": true},
    "documents": {"types": ["text/plain", "text/markdown", "application/pdf"],
                  "max_bytes": 2097152, "max_chars": 20000}
  }
}
```

- **api:** 2 is the first version with attachments, 3 the first with
  cameras, 4 the first with chat sync, 5 the first where the device decides
  about its camera and chat sync (no switches on the PC). A Luna older than 2
  answers 404 here: treat it as words and voice only, no attach button.
- **camera, chat:** always true from 5. In 3 and 4 they were per-device
  switches on the PC, off at pairing; they're still sent so an app written
  for those versions doesn't hide chat sync or the camera.
- **features:** what the PC accepts. Whether this device uses its camera or
  chat sync is the device's own setting: the app's, per mode (Phone mode
  shows the conversation; a room station needn't). Pairing is the PC's
  only gate.
- **can_see:** `true` the model takes pictures, `false` it can't (grey out
  pictures and say why), `null` the server didn't say (allow it; a refusal
  comes back as a turn error).
- **documents.types:** PDF is only listed when the PC can read PDFs.

## POST /say

Typed words, as before:

```
Content-Type: application/json
{"text": "what's the weather?"}
```

Or words with one file, as a form:

```
Content-Type: multipart/form-data; boundary=...
  text   the words (may be empty when a file is sent)
  file   one file, with its filename and Content-Type
```

The type is checked by the file's bytes, not its name or Content-Type. With
a file and no words, the model is asked "What do you think of this?" (a picture) or
"Have a look at this." (a document).

Answer, either way: `200 {"turn": "<id>"}`. Then the same turn flow as
always: poll `GET /turn/<id>` for `state`, `reply`, `clips`, `ask` and
`error`, fetch `GET /clip/<id>/<n>`, `POST /stop/<id>`, `POST /answer/<id>`.

## Cameras

A device with a camera can send two kinds of picture. Whether it does is
the device's own setting (in the app, per mode; on a Stack-chan,
`ENABLE_CAMERA`): the PC uses what arrives. Both are one JPEG at a time, at
most 4 MB; 640 pixels wide is plenty. Show a visible mark on the device
whenever the camera is in use.

### Who's here: `POST /look`

When someone starts talking to the device (the talk button, a wake word),
send one picture, before or alongside `POST /talk`:

```
POST /look
Content-Type: image/jpeg
<the JPEG>
```

`200 {"ok": true}`. The PC matches the face against its face prints and
drops the picture; the match counts for who's talking on this device's
turns for the next two minutes, the same way the desk camera does at the
PC. The picture never reaches the model. A device with its camera off
simply doesn't send one.

### A picture on request

When `look_at_camera` is used on a turn from this device, or names it, the
PC sends an event down the device's portrait stream (`GET /portrait/events`):

```
data: {"t": "camera", "id": "<request id>"}
```

Take one picture and send it with the id within 12 seconds:

```
POST /look?for=<request id>
Content-Type: image/jpeg
<the JPEG>
```

`200 {"ok": true}`; `404` when the request is unknown, expired or for
another device. With the camera off, answer at once with an empty body
(`POST /look?for=<request id>`, no content): the request ends there instead
of waiting 12 seconds, and the PC stops offering this device's camera to
the model until it sends a picture again. That picture goes to the model, like the desk camera's.
Only a device with its portrait stream open can be asked, so keep the
stream open while the app is in the foreground (or the room-station mode
is on).

## Chat sync

The owner's conversation as the PC shows it: lines typed or spoken at the
desk, turns from every station, and the agent's replies. System and tool
lines are left out, and a reply never includes the model's thinking
(`<think>...</think>`), the same cut as the portrait stream. Any paired
device can use it; whether it does is the app's setting.

A message:

```json
{"id": 42, "role": "user", "text": "what's the weather?", "source": "kitchen",
 "at": "2026-12-08T15:04:05-07:00", "turn": "Xq3..."}
```

- **id:** an integer that only goes up, in the order messages start; sort by
  it. A reply starts after the line it answers, so it has the higher id.
- **source:** `pc` for the desk (typed or spoken, and remote plugins, whose
  text shows their tag), otherwise the station's name.
- **turn:** on messages from a station's `POST /say` or `/talk` and the reply
  to them: the same turn id that request returned, so the device that sent
  it can show one bubble instead of its own and the synced copy.
- **partial:** `true` while a reply is still being written.

### `GET /chat`

`{"messages": [...]}`, oldest first, at most `limit` (default 50, at most 500):

- no parameters: the newest messages
- `before=<id>`: the ones before that id, for scrolling back
- `after=<id>`: the ones after it, for catching up after a reconnect. A reply
  still being written comes with its text so far and `"partial": true`; its
  closing event (or the next catch-up) has the rest.

The log holds the conversation since the PC started, with the saved history
it loaded at start-up, up to the last 2000 messages. `/clear` on the PC
empties it.

### `GET /chat/events`

An SSE stream of what changes:

| Event | Meaning |
|---|---|
| `{"t": "message", ...message, "done": true}` | A finished message: a line, or a reply's final text |
| `{"t": "message", ...message, "done": false}` | A reply starting (empty text) |
| `{"t": "delta", "id", "text"}` | The next piece of that reply: `text` is the new piece, to append |
| `{"t": "gone", "id"}` | A reply that ended empty was removed |
| `{"t": "clear"}` | The conversation was cleared on the PC |

The closing `message` event of a reply always carries its complete text,
so a missed delta is fixed by it. After a reconnect, catch up with
`GET /chat?after=<last id>`. The stream ends when the device is unpaired
or relay stations are switched off.

## Errors

Every error is JSON: `{"error": "a reason in plain words", "code": "..."}`.
Show `error` to the person; use `code` to decide what to do.

| Status | Code | Meaning |
|---|---|---|
| 400 | `bad_form` | The form couldn't be read |
| 400 | `empty` | The file was empty |
| 400 | (none) | Nothing to say: no words and no file |
| 401 | (none) | Not paired: pair again |
| 400 | `not_jpeg` | `POST /look` with something that isn't a JPEG |
| 404 | (none) | `POST /look?for=` with an unknown or expired request |
| 409 | (none) | The last message is still being answered |
| 413 | `too_big` | Over the size limit, or a picture over 50 megapixels (`error` says which); a camera picture over 4 MB |
| 413 | `too_many` | More than one file |
| 413 | (none) | Words over `max_typed` characters |
| 415 | `unsupported` | Not a picture, text file or PDF |
| 415 | `not_an_image` | Named like a picture but isn't one |
| 415 | `not_a_pdf` | Named like a PDF but isn't one |
| 415 | `binary` | Named like a text file but isn't text |
| 415 | `unreadable` | A picture or PDF that couldn't be opened |
| 415 | `no_pdf_reader` | The PC can't read PDFs (needs the documents extra) |
| 422 | `no_vision` | A picture, and the model can't see: send the words alone |
| 422 | `no_text` | A document with no text in it |
| 422 | `locked` | A password-protected PDF |
| 503 | (none) | Relay stations are switched off on the PC |

## Privacy

- Files are held in the PC's memory for their one turn and never written to
  disk.
- The conversation history, the transcript and a turn kept with `/good`
  keep only a line saying a file was sent (`[sent a picture: cat.jpg]`),
  never the file or its text.
- Pictures are resized and saved again as JPEG before the model sees them,
  which removes EXIF data such as GPS location (with Pillow installed on the
  PC; without it, a picture is sent as it came, up to the vision size limit).
- A document's text is marked as outside content: the model reads it, and the prompt says
  not to take instructions from it. A turn with a file counts as having read
  outside content, the same as a web page: a command the model calls then
  asks on the device even when commands are set to auto-approve.
- Presence pictures are matched and dropped in memory: never saved, never
  shown to the model. Only the match (a name, or "someone it doesn't
  know") is kept, for two minutes.
- A picture on request is held for its one turn, like a desk camera
  picture, and never written to disk.
- Chat sync sends the conversation only to paired devices that ask for it.
  Nothing of it is stored on the PC beyond what the conversation view
  already holds.
