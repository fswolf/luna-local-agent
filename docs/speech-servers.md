# Speech servers

Luna doesn't make its own voice. It sends each sentence to a speech
server and plays the audio that comes back. Kokoro (through kokoro-reader)
is the default, but any server that speaks one of Luna's three protocols
works. This page compares the servers that have been tried, explains how
to point Luna at one, and covers the usual problems.

Setting up the protocols themselves is in [Install](install.md#using-a-different-speech-server).

## The short version

| Server | Speed (CPU) | Weight | Languages | Voice cloning | Verdict |
|---|---|---|---|---|---|
| **Kokoro** (kokoro-reader) | fast | lightest (full speed on 6 threads) | English good, others weak | no | the default |
| **Pocket TTS** (Kyutai) | same as Kokoro | needs about 15 threads to match Kokoro on 6 | English, French, German, Portuguese, Italian, Spanish | yes, but fussy about the clip | a good second choice, especially for other languages |
| **Chatterbox** (full model) | far too slow | heavy | English | yes, good even from a short clip | not usable for live replies |
| **Qwen3-TTS** | far too slow | heavy | several | yes | not usable for live replies |
| **Chatterbox Nano** | not tested yet | small (about 110M) | English | yes | still to test |

All of these were tried on the CPU of a home server, speaking Luna's
replies live. "Too slow" means the voice lagged far behind the text. Both
slow ones could still suit work where nobody is waiting, such as voicing
a video.

## Which settings point Luna at a server

Three settings, on the settings page or with `/set`:

- **`tts.provider`**: the protocol. `kokoro` for kokoro-reader, `openai`
  for anything speaking the OpenAI speech API (Pocket TTS, Kokoro-FastAPI
  and most others), `elevenlabs` for ElevenLabs.
- **`tts.url`**: the server's address, for example `http://192.168.1.50:49112`.
- **`voice`**: the voice, by its **id** on that server.

`tts.provider` and `tts.url` take effect after a restart. `voice` is live:
the next sentence uses the new voice.

### Use the id, exactly as written

A server's voice list usually has an `id` and a `name` for each voice.
Luna sends whatever is in `voice` untouched, and the server looks it up
by id, capitals included. If the list says
`{"id": "luna2", "name": "Luna2"}`, then `luna2` works and `Luna2` gets
"voice not found".

To see the ids on an OpenAI-style server:

```
curl -s http://SERVER:PORT/v1/voices
```

`/voice` in Luna lists them too when the server offers a list.

## Kokoro

The default, and still the lightest option by a wide margin. It runs
at full speed on 6 CPU threads (more doesn't make it faster), starts
speaking almost at once, and its
voices are well liked. Its weakness is languages: it has voices for
several, but anything other than English sounds noticeably worse. See
[Install](install.md) for setting it up.

## Pocket TTS

[Pocket TTS](https://huggingface.co/kyutai/pocket-tts) is Kyutai's small
(about 100M parameters) speech model, built to run on the CPU. Tried side
by side with Kokoro:

- **Speed:** the same as Kokoro. Speech starts by the time the reply has
  finished streaming.
- **Weight:** heavier than Kokoro. Kokoro limited to 6 threads and Pocket
  TTS using all 15 generated at the same speed, so it takes roughly two and
  a half times the CPU for the same result. It still didn't bog the server
  down; it was fine as a background service while streaming.
- **Pronunciation:** better than Kokoro.
- **Voices:** eight built in (alba, azelma, cosette, eponine and fantine
  are female; javert, jean and marius are male). They're well made, but
  whether you like them is a matter of taste.
- **Languages:** English, French, German, Portuguese, Italian and Spanish.
  This is the main reason to pick it over Kokoro.
- **Cloning:** yes, from a WAV file. It copies everything in the clip,
  though, so it needs a clean one (see below).

### Running it with Docker

Kyutai's own `pocket-tts serve` doesn't speak the OpenAI speech API. The
community image `thegmpteam/pockettts-server` does, so Luna reaches it with
`tts.provider openai`. It's amd64 only and has no password, so keep it on
your own network.

```
docker run -d --name pockettts-server -p 49112:49112 \
  -v /srv/pockettts/voices:/app/voices:ro \
  -v /srv/pockettts/cache:/home/pockettts/.cache/huggingface \
  thegmpteam/pockettts-server:beta
```

- **The cache folder** keeps the downloaded model, so it isn't fetched
  again after a restart. The container runs as user 1000, so that folder
  has to belong to it, or the first start fails with "Permission denied":
  `sudo chown -R 1000:1000 /srv/pockettts/cache`.
- **The voices folder** is where cloning clips go. The container only
  reads it, so it can belong to whoever copies files in (on Unraid,
  `nobody:users` with `chmod -R 775` lets you copy over the network share).
- **On Unraid**, the same settings go in the Add Container page: port
  49112, the two paths, and any variables below.

Then in Luna:

```
/set tts.provider openai
/set tts.url http://SERVER:49112
/set voice alba
```

and restart.

### Languages

One language model is loaded at a time, chosen with the variable
`POCKET_TTS_LANGUAGE` on the container. For two languages, run a second
container on another port with a different language, and point Luna at
whichever one you want.

### Limiting the CPU

The image documents `POCKET_TTS_TORCH_THREADS` for the number of threads
(4 by default), but in testing it still spread across every core. To be
sure, cap the container itself: add `--cpus=6` (or any number) to
`docker run`, or to **Extra Parameters** on Unraid. Fewer cores leaves more
for everything else, but unlike Kokoro it slows down: its speed above was
with all 15 threads.

### Cloning a voice

1. Put a WAV file in the voices folder and restart the container. It
   shows up in `/v1/voices` with `"type": "custom"`, its id taken from the
   file name (`luna2.wav` becomes `luna2`).
2. **Unlock the cloning model.** Built-in voices use open weights, but
   cloning uses a separate model that Kyutai gates on Hugging Face. Until
   it's unlocked, a custom voice is listed but fails with HTTP 400:
   "We could not download the weights for the model with voice cloning".
   To unlock it:
   - log in to Hugging Face, open
     [kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts) and
     accept the terms;
   - make a **Read** token (Settings, Access Tokens);
   - add a variable `HF_TOKEN` with that token to the container and
     restart it.

   The first sentence in a custom voice is slow while the model
   downloads into the cache folder. After that it loads from the cache.
3. **Optional, fully offline:** once a cloned sentence has worked, add
   `HF_HUB_OFFLINE=1` to the container. It then never contacts Hugging
   Face and uses only what's cached. The token can go too.

Only clone a voice you have the right to use: your own, or one whose
owner has agreed.

### What makes a good cloning clip

Pocket TTS is small, and it copies the whole clip, background included.
A clip that sounds fine to the ear can still clone badly: in testing, a
clip cut from stream audio (music and compression under the voice the
whole time, never quieter than about -28 dB) came out with a windy hiss
on everything. The same clip cloned reasonably well in the much larger
Chatterbox, so this is Pocket TTS being less forgiving, not the clip being
unusable everywhere.

What works better:

- one person talking, with nothing behind them: no music, game sound or echo;
- normal, steady speech, not shouting, laughing or a heavy character voice;
- about 10 to 30 seconds, with real pauses between phrases (the level
  dropping to near silence);
- mono WAV.

If the only clip you have has background sound, separate the voice first
with a vocal isolator such as [Demucs](https://github.com/facebookresearch/demucs)
(`demucs --two-stems=vocals clip.wav`). For a clean reference to compare
servers fairly, the public-domain [LJ Speech](https://keithito.com/LJ-Speech-Dataset/)
recordings work well.

### Things that trip people up

- **"Voice not found":** the voice is written differently from its id,
  usually capitals. Copy the id from `/v1/voices`.
- **Clicking instead of speech when testing with curl:** a `!` inside a
  double-quoted command line makes bash try history expansion ("event not
  found"), the server returns an error instead of audio, and the player
  plays the error as clicks. Put the JSON in single quotes, or leave the
  `!` out.
- **Speed:** the image doesn't document a speed setting, so Luna's
  `tts.speed` may have no effect with it.

## Chatterbox

[Chatterbox](https://github.com/resemble-ai/chatterbox) (Resemble AI, about
500M) clones voices well, even from a couple of seconds of a noisy clip.
On the CPU, though, it's far too slow for live replies. Luna ships a
small server for it in `tts/chatterbox/` (it speaks Luna's own protocol)
for anyone with a GPU that can keep up.

**Chatterbox Nano**, the 110M version, is the next one to test: small
enough for the CPU, with cloning, English only. It has been archived by
Resemble, so it no longer gets updates, and it watermarks its audio by
default.

## Qwen3-TTS

Tried through `tts/qwen3/` (qwentts.cpp). Good quality, but far too slow
for live replies on the hardware tried.
