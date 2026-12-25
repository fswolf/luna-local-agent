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
| **irodori-tts-server** (Irodori-TTS) | over 10x real time on the CPU (its own figures) | about 1B model, 5 GB download, 8 GB RAM | Japanese only | yes, from a few seconds of audio, or a voice described in words | the pick for Japanese (a user runs it with Luna) |
| **Chatterbox Nano** | not quite real time: a few seconds' wait after each reply | very heavy on the CPU despite its size | English only | yes, and only that: no built-in voices; the best cloning that's fast enough to try | the pick for a cloned voice if you can live with the delay |

All of these but irodori were tried on the CPU of a home server, speaking
Luna's replies live (irodori's row is its own figures, and a user who runs it
with Luna for Japanese). "Too slow" means the voice lagged far behind the text. Both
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

## Chatterbox Nano

[Chatterbox Nano](https://huggingface.co/ResembleAI/chatterbox-nano) is the
110M version of Chatterbox, small enough to run on the CPU. Tried through
Luna on a home server, it's the best voice cloning so far that comes close
to live speed, but it doesn't quite get there:

- **Clone only.** It has no built-in voices at all: every voice comes from a
  reference clip of about 10 seconds, and with no clip it can't speak. So it's
  the choice for a cloned voice, not a drop-in replacement for Kokoro.
- **English only.** For other languages, use Pocket TTS.
- **Forgiving of the clip.** The same noisy clip that came out with a windy
  hiss on Pocket TTS sounded good on Nano, much like full Chatterbox.
- **Speed.** Close to real time but not there: after a reply finishes on
  screen there's a noticeable delay of a few seconds before the voice starts.
  A first test spoke a 4.5-second sentence in 6.6 seconds on 8 CPU threads.
- **Weight.** Very heavy on the CPU while it speaks, far more than Kokoro,
  despite being a small model. Not something to leave running next to a game
  or a stream on the same machine.
- **Verdict.** The best option for a cloned voice of everything tried, and
  the fastest of the cloners. For everyday use, Kokoro is still better by a
  wide margin: faster, much lighter, and it starts talking almost at once. A
  graphics card might close the gap; that hasn't been tried.
- It watermarks its audio by default (Resemble's PerTh).

### Running it

There's no Docker image for it yet: the community Chatterbox servers support
the other Chatterbox models but not Nano. It installs on any Linux machine with
Python 3.11:

```
python3 -m venv ~/nano-tts/venv
~/nano-tts/venv/bin/pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
~/nano-tts/venv/bin/pip install git+https://github.com/resemble-ai/chatterbox.git
```

The release on pip doesn't have Nano yet ("unexpected keyword argument
'nano'"), so install from GitHub as above. The first start downloads about
3 GB from Hugging Face (no token needed) and then loads in about half a minute.
In Python it loads with:

```
from chatterbox.tts_turbo import ChatterboxTurboTTS
model = ChatterboxTurboTTS.from_pretrained(device="cpu", nano=True)
wav = model.generate(text, audio_prompt_path="clip.wav")
```

Luna needs it behind a server speaking the OpenAI speech API, like Pocket
TTS, and then it's the same three settings: `tts.provider openai`, the
server's address, and the clip's name as the voice.

If it fails with "expected scalar type Double but found Float", the clip came
through librosa as 64-bit floats and the model wants 32-bit: convert the audio
to float32 before it reaches the model.

## irodori-tts-server: Japanese

For Japanese, Kokoro isn't reliable (on a kokoro-reader that runs every voice
through English pronunciation, Chinese comes out as "Chinese letter" and
Japanese as silence). [irodori-tts-server](https://github.com/w-okada/irodori-tts-server)
runs DeNA's **Irodori-TTS v5 Small**, a Japanese speech model, and a Luna user
has it working with Luna this way. It's MIT licensed, models included.

- **No Python, PyTorch or Docker.** The engine is written in C++: download,
  unpack, run.
- **Fast on the CPU.** Its own figures: more than 10x faster than real time on
  the CPU (on a Core i9-14900KF, about 0.2 seconds for 5.6 seconds of audio).
  A GPU is optional: CUDA on Linux, Direct3D 12 on Windows (any vendor), Metal
  on a Mac.
- **Cloning** from a few seconds of reference audio, or a voice described in
  words. The built-in default is a male voice.
- **Japanese only**, and about 5 GB of models on first start; 8 GB of RAM
  recommended.
- **Linux:** x86-64 with AVX2 and glibc 2.39 or newer (Ubuntu 24.04 or later;
  Debian 12 is too old). Windows and Apple silicon builds too.

### Setting it up

Download `linux-x86_64.tar.gz` from the
[releases](https://github.com/w-okada/irodori-tts-server/releases), unpack it,
and start the server (it listens on `127.0.0.1:18889`):

```
chmod +x irodori-server
./irodori-server
```

Download the model and the codec, then check until both say `installed`:

```
BASE=http://127.0.0.1:18889
curl -sS -X POST "$BASE/api/v1/downloads/pdd-4-step"
curl -sS -X POST "$BASE/api/v1/downloads/codec"
curl -sS "$BASE/api/v1/downloads"
```

Pick the model and start the engine:

```
curl -sS -X PATCH "$BASE/api/v1/settings" -H 'Content-Type: application/json' \
  -d '{"model_id":"pdd-4-step","decoder":"standard"}'
curl -sS -X POST "$BASE/api/v1/engine/start?wait=1"
```

### Your own voice

Make a reference clip (mono, 24 kHz), create a voice, and upload the clip to it:

```
ffmpeg -i input.mp3 -ac 1 -ar 24000 -c:a pcm_s16le reference.wav
curl -sS -X POST "$BASE/api/v1/voices" -H 'Content-Type: application/json' -d '{"name":"luna"}'
curl -sS "$BASE/api/v1/voices"
curl -sS -X PUT "$BASE/api/v1/voices/<the voice id>/ref" -H 'Content-Type: audio/wav' --data-binary "@reference.wav"
```

The voice's **id** (the long one, like `24d70b28-5f9f-...`) is what goes in
Luna's `voice` setting, not its name. A longer, cleaner reference gives a
better voice: 10 to 30 seconds of one speaker, nothing behind them.

### Pointing Luna at it

- `tts.provider`: `openai`
- `tts.url`: `http://127.0.0.1:18889`
- `voice`: the voice id

With Luna on another machine, start the server with `--host 0.0.0.0 --token
<something>` and use its address instead. The connection isn't encrypted, so
only on a network you trust. (How the token is sent isn't confirmed yet; if
it's a standard key, Luna's `tts.api_key` carries it.)

### Starting it at boot

A script for cron's `@reboot`, which waits for the server before starting the
engine:

```
nohup /path/to/irodori-server >/dev/null 2>&1 &
until curl -sS -X POST "http://127.0.0.1:18889/api/v1/engine/start?wait=1" >/dev/null 2>&1; do sleep 2; done
```

## Qwen3-TTS

Tried through `tts/qwen3/` (qwentts.cpp). Good quality, but far too slow
for live replies on the hardware tried.
