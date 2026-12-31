# Music: playing it, listening and dancing

## Playing your music

Ask for something, the way you'd ask a smart speaker:

> *"Play some Daft Punk."* *"Put on my chill folder."* *"Play something."*
> *"Skip this."* *"Go back."* *"Turn the music down."* *"What's playing?"*
> *"What music do I have?"*

Luna plays the songs in your music folder: MP3, FLAC, OGG and WAV, in any
folders under it. No accounts, nothing to sign up for, and it works the same
on Linux, Windows and macOS.

- **Your music folder:** `~/Music` unless you pick another in the settings
  (Music, Browse…), or set `music.folder`.
- **What it finds:** a song, an artist, an album or a folder, by the tags in
  the files (artist, album, title) and by folder and file names when there
  are no tags. An artist plays shuffled, an album in order, a song and then
  more by that artist. "Play something" shuffles everything.
- **What the tool can do:** play, add to the queue, pause, resume, skip,
  go back (a few seconds into a song, back to its start), stop, louder,
  quieter, a volume of its own (`music.volume`, 0 to 100), repeat the queue,
  say what's playing and list what's there.
- **Out of the way of the voice:** with `music.duck` on (the default) the
  music drops to a quarter while a reply is spoken and to half while the mic is
  recording, so speech is heard and the microphone isn't full of the song. On
  speakers with an open mic or "hey Luna", the song can still get into the
  mic; a headset avoids it.
- **The rest of Luna gets it:** the situation lines say what's
  playing, "pause the music" works through `control_audio` too, and with
  listening on (below) Luna's own songs are analysed like any other player's.

The songs are listed once into `agent/music_index.json`, so a big folder is
read the first time and quickly after that. The player is two small Python
packages (miniaudio plays, mutagen reads the tags) that the installer puts
in. A folder that isn't there, or a song that won't open, gets a reply saying so.

## Hearing it

Play a song and Luna can tell what style it is and where its beat falls. The agent
can comment on it ("ooh, dub techno"), the avatar dances to energetic music on the
portrait in time with it, bobs its head to calm songs, and sometimes brings
out the rave set (pacifier and glow sticks) for rave styles. The glow sticks
pulse on the beat, and with them out the avatar dances the glow stick dance, made
for them.

Optional and off by default. The listening runs as a small service on the model
server (or the same PC), the way the model server does. The desktop only
records a short clip and asks.

## How it works

1. When your player (anything `playerctl` sees: Spotify, a browser tab,
   mpv...) starts a new track, Luna waits about 10 seconds to get past the
   intro.
2. It records 8 seconds of what your speakers are playing. That's the sound
   card's monitor, never the microphone, and not while a reply is playing.
3. It sends the clip to the listening service, which answers in about half
   a second:
   - music, talking, or talking over music (Google's YAMNet, which was trained on
     everyday sounds: speech, music, effects, crowds)
   - the style, from 400 Discogs styles (techno, dubstep, drum and bass, trap...)
   - the tempo, where the beats fall, and how heavy the bass is
4. It looks again every 3 minutes while the track plays, and goes by what
   it has heard most (a tie keeps what it had). Ten seconds into an episode
   is often its theme song; a few looks later it's mostly talking, and the
   avatar stops dancing. The looks also follow a long mix's tempo. A song
   that comes back within half an hour keeps what was heard, and is looked
   at again for its beat.
5. When the player's title looks like an episode ("S29:E6", "S01E06"), or
   mpv or VLC is playing a video file, Luna is told she's watching, not
   listening, and the avatar doesn't dance unless the latest look heard
   music alone. It's a hint only: a film in a browser often says nothing
   about being a film, and the looks sort that out.

Each clip is sent and thrown away. Nothing leaves your network.

| Detected | Portrait response |
|---|---|
| Energetic music (fast, or a rave style) | Dances when idle and in a fitting mood, matched to the song's tempo, with short breaks of nodding on the beat |
| Rave styles (techno, house, trance, dubstep, DnB, hardstyle, trap...) | Sometimes puts on the rave set; it comes off when the music stops. While the glow sticks are out (from this or `/rave`), the avatar dances `glowstick_dance`: fists pumping, sticks up and swaying overhead, arms crossing and flung wide |
| A calm song | Nods its head on the beat, a smooth nod that eases in and out (every other beat on songs over 140 bpm); sometimes a slow sway (`music_sway`) instead |
| Talking (a vlog, a podcast) | Nothing: it isn't music |
| Talking over music (a cartoon with its score, an ad) | Nods on the beat, no dancing |
| Neither (game sounds, a crowd, effects) | Nothing |

No dancing while you're talking, while the avatar is dozing or holding
the coffee, book or plushie, or while arousal is in the aroused band or a grudge is running.

## Setting it up

On the model server (the machine running llama.cpp), from Luna's folder:

```bash
server/music/install.sh
```

It puts a Python venv and the style model in `~/.local/share/luna-listen`,
checks itself with a made-up 128 BPM beat, and starts a `luna-listen`
service on port 8795 that comes back on boot. It ends with the line to
type into Luna:

```
/set music.url http://192.168.0.186:8795
```

Use `--no-service` to run it yourself instead, `--port` for another port, and
`remove` to take the service away again. To run it on the same PC as Luna,
use the same steps and `/set music.url http://127.0.0.1:8795`.

To update it, copy the new `server/music/` over (`listen.py` and
`install.sh`) and run `install.sh` again: it keeps what it already
downloaded, fetches anything new (YAMNet, the first time) and restarts the
service.

On the desktop Luna needs `playerctl`, plus `parec` (PipeWire or PulseAudio)
or `ffmpeg` to record.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `music.folder` | empty (`~/Music`) | The folder songs are played from |
| `music.volume` | 60 | How loud they play, 0 to 100 |
| `music.duck` | true | Quieter while a reply plays and while the mic records |
| `music.url` | empty (off) | The listening service |
| `music.after` | 10 | Seconds into a track before the clip is recorded |
| `music.seconds` | 8 | Seconds recorded (3-20) |
| `music.dance` | true | Dance and nod on the portrait |
| `music.rave` | true | Rave styles sometimes bring out the rave set |

`/music` shows the last analysis. `/music now` listens again.

## The style model

The style model is Discogs-EffNet by the Music Technology Group (Universitat
Pompeu Fabra), run with onnxruntime. Its licence is **CC BY-NC-SA 4.0: free
for personal and open-source use, not for selling.** That's why the
installer downloads it rather than Luna shipping it. Without the model the
service still finds the tempo and beat, and guesses music from the beat
alone.

It is trained on Discogs' styles, so a very new or niche genre is named by its
nearest one (phonk, for example, isn't a Discogs style yet).

## Music or not: YAMNet

The style model was only trained on records: its "Non-Music" styles are spoken-word
albums, not a cartoon or a game video, so dialogue with sound effects and a
score came back as "experimental" music. Whether a clip is music at all is
YAMNet's call: Google's model of 521 everyday sounds from AudioSet, Apache
2.0, an ONNX export the installer fetches (pinned to one version and
checked against its checksum). It scores every second of the clip for
speech and for music:

- talking through half the clip or more: speech, or mixed when there's
  music under it too
- otherwise music through most of it: music (singing counts as music, not
  talk)
- a little of either: mixed
- neither: not music

The log shows the shares for each track ("talking 70% of it, music 40%")
next to the styles, so a wrong call can be checked. Without YAMNet the
styles decide, as before.
