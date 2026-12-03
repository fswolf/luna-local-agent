"""Her music player: songs from your music folder, played on her own.

"Play some Daft Punk", "put on my chill folder", "play something",
"skip", "turn it down", "what's playing?". The same on Linux, Windows
and macOS, with nothing to sign up for:

- your music folder (music.folder, ~/Music when it's empty): MP3, FLAC,
  OGG and WAV, in any folders under it
- decoded and played by miniaudio (pip, one package with its own builds
  for all three systems): no ffmpeg, no VLC, no media player of the
  system's; out through the system's own mixer, beside her voice
- artist, album and title from the files' tags (mutagen); without tags,
  the folder and file names stand in
- quieter while she talks and while she's listening to you (music.duck),
  so her voice comes through and the microphone doesn't hear the song

The list of songs is kept in agent/music_index.json, so a big folder is
read once: after that only new and changed files are looked at.
"""
import json
import os
import random
import re
import threading
import time

import config
from core import logbook

EXTENSIONS = (".mp3", ".flac", ".ogg", ".oga", ".wav")   # what miniaudio decodes
RATE = 44100
CHANNELS = 2
MAX_FILES = 50000            # a folder bigger than this is read this far
RESCAN = 10 * 60             # a list older than this is checked for new files
RESTART_AFTER = 5            # previous this far into a song starts it again
# Words that say how, not what: "play some music", "play my phonk folder",
# "put on something" - with nothing else left, it's everything, shuffled
FILLER = {"the", "a", "an", "by", "some", "my", "any", "song", "songs", "album", "albums", "folder", "folders",
          "music", "play", "put", "on", "something", "anything", "random", "shuffle", "shuffled",
          "whatever", "tunes", "stuff", "track", "tracks", "please", "me", "of", "from"}
# How loud next to the volume, by what she's doing (music.duck)
DUCK = {"speaking": 0.25, "recording": 0.1, "listening": 0.5}

_lock = threading.RLock()
_scanning = threading.Lock()  # one read of the folder at a time: a second waits for it
_index = {"folder": None, "tracks": [], "at": 0.0}
_state = {"device": None, "source": None, "queue": [], "pos": -1, "paused": False, "repeat": False,
          "gain": 0.0, "stage": "", "frames": 0, "ended": threading.Event(), "worker": None, "error": "",
          "gen": 0}


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def folder():
    f = str(getattr(config, "MUSIC_FOLDER", "") or "").strip()
    return os.path.abspath(os.path.expanduser(f or "~/Music"))


def volume():
    try:
        return max(0, min(100, int(getattr(config, "MUSIC_VOLUME", 60))))
    except (TypeError, ValueError):
        return 60


def available():
    try:
        import miniaudio  # noqa: F401
    except ImportError:
        return False
    return os.path.isdir(folder())


def why_unavailable():
    try:
        import miniaudio  # noqa: F401
    except ImportError:
        return "miniaudio isn't installed (pip install miniaudio, or run the installer again)"
    return f"there's no music folder at {folder()} (set music.folder in the settings)"


# ---------------------------------------------------------------------------
# The list of songs
# ---------------------------------------------------------------------------
def _index_file():
    return os.path.join(config.BASE_DIR, "agent", "music_index.json")


def _tags(path):
    """(artist, album, title, track number), as much as the file says."""
    try:
        import mutagen

        f = mutagen.File(path, easy=True)
    except Exception:
        return "", "", "", 0
    if not f or not f.tags:
        return "", "", "", 0

    def one(key):
        v = f.tags.get(key)
        return str(v[0]).strip() if v else ""

    m = re.match(r"\d+", one("tracknumber"))
    return one("artist") or one("albumartist"), one("album"), one("title"), int(m.group()) if m else 0


def _guess(rel):
    """Artist, album and title from where the file is, for files without
    tags: Artist/Album/01 - Title.mp3 and Artist - Title.mp3 are the usual."""
    parts = rel.replace("\\", "/").split("/")
    stem = os.path.splitext(parts[-1])[0]
    m = re.match(r"^(\d{1,3})[\s._-]+(.*)$", stem)
    number, stem = (int(m.group(1)), m.group(2)) if m else (0, stem)
    artist, _, title = stem.partition(" - ") if " - " in stem else ("", "", stem)
    if not artist and len(parts) >= 3:
        artist = parts[-3]
    album = parts[-2] if len(parts) >= 2 else ""
    return artist.strip(), album.strip(), title.strip(), number


def scan(force=False):
    """The songs in the music folder: [{path, rel, artist, album, title, number}]."""
    with _scanning:
        return _scan(force)


def _scan(force):
    root = folder()
    with _lock:
        fresh = _index["folder"] == root and time.monotonic() - _index["at"] < RESCAN
        if fresh and not force:
            return _index["tracks"]
    try:
        with open(_index_file(), encoding="utf-8") as f:
            saved = json.load(f)
        known = saved.get("files", {}) if saved.get("folder") == root else {}
    except (OSError, ValueError, AttributeError):
        known = {}

    files, read = {}, 0
    for dirpath, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            if not name.lower().endswith(EXTENSIONS) or name.startswith("."):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root)
            try:
                st = os.stat(path)
            except OSError:
                continue
            old = known.get(rel)
            if old and old[0] == int(st.st_mtime) and old[1] == st.st_size:
                files[rel] = old
            else:
                artist, album, title, number = _tags(path)
                g = _guess(rel)
                files[rel] = [int(st.st_mtime), st.st_size, artist or g[0], album or g[1], title or g[2],
                              number or g[3]]
                read += 1
            if len(files) >= MAX_FILES:
                break
        if len(files) >= MAX_FILES:
            logbook.warn("music", "the music folder has over %d songs: only the first %d are listed",
                         MAX_FILES, MAX_FILES)
            break

    if read or len(files) != len(known):
        try:
            os.makedirs(os.path.dirname(_index_file()), exist_ok=True)
            tmp = _index_file() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"folder": root, "files": files}, f)
            os.replace(tmp, _index_file())
        except OSError as e:
            logbook.warn("music", "couldn't save the list of songs: %s", e)
        logbook.info("music", "%d songs in %s (%d read just now)", len(files), root, read)

    tracks = [{"path": os.path.join(root, rel), "rel": rel, "artist": v[2], "album": v[3], "title": v[4],
               "number": v[5]} for rel, v in files.items()]
    with _lock:
        _index.update(folder=root, tracks=tracks, at=time.monotonic())
    return tracks


def start():
    """At startup: list the songs in the background, so the first "play
    something" doesn't wait for a whole drive to be read (1626 songs on a
    USB drive took half a minute)."""
    if available():
        threading.Thread(target=scan, daemon=True, name="music-list").start()


# ---------------------------------------------------------------------------
# Finding what was asked for
# ---------------------------------------------------------------------------
def _words(text):
    return re.findall(r"[a-z0-9]+", str(text or "").lower().replace("'", ""))


def _album_order(tracks):
    return sorted(tracks, key=lambda t: (t["rel"].rsplit(os.sep, 1)[0], t["number"] or 999, t["rel"]))


def find(query, shuffle=None):
    """(songs to play in order, what they are) for what was asked: a song,
    an artist, an album or a folder, or everything. ([], why) when
    nothing matches."""
    tracks = scan()
    if not tracks:
        return [], f"there's no music in {folder()}"
    want = set(_words(query)) - FILLER
    if not want:
        picked = list(tracks)
        random.shuffle(picked)
        return picked, f"everything, shuffled ({len(picked)} songs)"

    def hits(text):
        have = set(_words(text))
        return sum(1 for w in want if w in have or any(h.startswith(w) for h in have if len(w) >= 3))

    def best(field):
        scored = [(hits(field(t)), t) for t in tracks]
        top = max((s for s, _ in scored), default=0)
        return top, [t for s, t in scored if s == top and top]

    # the field that explains the most of what was said wins; a tie goes to the
    # bigger thing (an artist over one of their song titles), what people mostly mean
    folder_of = lambda t: os.path.dirname(t["rel"])                  # noqa: E731
    options = [("artist", best(lambda t: t["artist"])), ("album", best(lambda t: t["album"])),
               ("folder", best(folder_of)),
               ("song", best(lambda t: f"{t['title']} {t['artist']} {os.path.basename(t['rel'])}"))]
    kind, (score, found) = max(options, key=lambda o: o[1][0])
    if score < max(1, (len(want) + 1) // 2):
        return [], f"nothing in the music folder matches {query!r}"

    if kind == "song":
        found = found[:1]
        rest = [t for t in tracks if t["artist"] and t["artist"] == found[0]["artist"] and t is not found[0]]
        random.shuffle(rest)
        picked = found + rest
        what = f"{_name(found[0])}" + (f", then more {found[0]['artist']}" if rest else "")
    else:
        picked = _album_order(found)
        if shuffle or (shuffle is None and kind == "artist"):
            random.shuffle(picked)
        # a folder with folders in it: name the one asked for, not the first song's
        label = found[0][kind] if kind != "folder" else os.path.commonpath([folder_of(t) for t in found])
        what = f"{kind} {label} ({len(picked)} song{'s' if len(picked) != 1 else ''})"
    return picked, what


def _name(t):
    return " - ".join(p for p in (t["artist"], t["title"] or os.path.basename(t["rel"])) if p)


# ---------------------------------------------------------------------------
# Playing
# ---------------------------------------------------------------------------
def _gain_target():
    g = (volume() / 100.0) ** 2                    # loudness feels squared: 50 sounds like half
    if getattr(config, "MUSIC_DUCK", True):
        g *= DUCK.get(_state["stage"], 1.0)
    return g


def _feed():
    """What the sound card pulls from: the current song with its volume,
    or silence while paused or between songs.

    The sound card's own thread runs this, so it never waits for the lock:
    when something else holds it (a song being opened), it hands back a
    moment of silence instead. 2026-12-03: it waited, while the device it
    was feeding was being started under that same lock - and the whole of
    Luna stopped, stop button and all."""
    import numpy as np

    frames = yield b""
    while True:
        out = b""
        if not _lock.acquire(blocking=False):
            frames = yield out
            continue
        try:
            source = _state["source"]
            if source is not None and not _state["paused"]:
                try:
                    chunk = source.send(frames)
                except StopIteration:
                    chunk = None
                except Exception as e:
                    logbook.warn("music", "stopped decoding: %s", e)
                    chunk = None
                if chunk is None or len(chunk) == 0:
                    _state["source"] = None
                    _state["ended"].set()
                else:
                    _state["frames"] += len(chunk) // CHANNELS
                    a = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
                    start, end = _state["gain"], _gain_target()
                    n = len(a) // CHANNELS
                    ramp = np.linspace(start, end, n, dtype=np.float32).repeat(CHANNELS)   # no clicks
                    out = np.clip(a * ramp, -32768, 32767).astype(np.int16).tobytes()
                    _state["gain"] = end
        finally:
            _lock.release()
        frames = yield out


def _open(track):
    """Start one song. False (and why in _state['error']) if it won't play."""
    import miniaudio

    try:
        source = miniaudio.stream_file(track["path"], output_format=miniaudio.SampleFormat.SIGNED16,
                                       nchannels=CHANNELS, sample_rate=RATE)
    except Exception as e:
        _state["error"] = f"couldn't play {track['rel']}: {e}"
        logbook.warn("music", "%s", _state["error"])
        return False
    with _lock:
        if _state["device"] is None:
            try:
                device = miniaudio.PlaybackDevice(output_format=miniaudio.SampleFormat.SIGNED16,
                                                  nchannels=CHANNELS, sample_rate=RATE, app_name="Luna")
                feed = _feed()
                next(feed)
                device.start(feed)
            except Exception as e:
                _state["error"] = f"couldn't open the sound output: {e}"
                logbook.warn("music", "%s", _state["error"])
                return False
            _state["device"] = device
            _state["gain"] = 0.0                    # fades in from silence
        _state.update(source=source, paused=False, frames=0, error="")
        _state["ended"].clear()
    logbook.info("music", "playing %s", track["rel"])
    return True


def _worker(gen):
    """Moves on to the next song when one ends. Each start of the music has
    its own: one left from music that was stopped sees the number change
    and goes, rather than skipping a song of the new."""
    while True:
        _state["ended"].wait()
        with _lock:
            if _state["device"] is None or _state["gen"] != gen:
                return
            _state["ended"].clear()
        if not _step(1):
            if _state["gen"] == gen:
                stop()
            return


def _step(by):
    """Move through the queue and play; False at the end of it. Under the
    lock all the way: a skip just as a song ends moves on once, not twice."""
    with _lock:
        queue = _state["queue"]
        pos = _state["pos"] + by
        if pos >= len(queue):
            if not (_state["repeat"] and queue):
                return False
            pos = 0
        pos = max(pos, 0)
        for _ in range(len(queue)):             # skip a song that won't play
            _state["pos"] = pos
            if _open(queue[pos]):
                return True
            pos += 1 if by >= 0 else -1
            if not 0 <= pos < len(queue):
                return False
        return False


def _start(tracks):
    with _lock:
        _state.update(queue=list(tracks), pos=-1)
    if not _step(1):
        return False
    with _lock:
        w = _state["worker"]
        if w is None or not w.is_alive() or w.gen != _state["gen"]:
            w = threading.Thread(target=_worker, args=(_state["gen"],), daemon=True, name="music")
            w.gen = _state["gen"]
            _state["worker"] = w
            w.start()
    return True


def _close():
    with _lock:
        device, _state["device"] = _state["device"], None
        _state.update(source=None, paused=False)
        _state["gen"] += 1
        _state["ended"].set()                      # lets the worker see there's nothing left
    if device is not None:
        try:
            device.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# What she (and the rest of Luna) calls
# ---------------------------------------------------------------------------
def current():
    with _lock:
        q, pos = _state["queue"], _state["pos"]
        return q[pos] if _state["device"] is not None and 0 <= pos < len(q) else None


def active():
    """A song is loaded (playing or paused)."""
    return current() is not None


def playing():
    return active() and not _state["paused"]


def play(query="", shuffle=None):
    if not available():
        return f"Can't play music: {why_unavailable()}."
    tracks, what = find(query, shuffle)
    if not tracks:
        return f"Nothing played: {what}. Tell the user; don't name songs that aren't there."
    if not _start(tracks):
        return f"Couldn't play it: {_state['error'] or 'the songs would not open'}."
    return f"Playing {what}. Now: {_name(current())}."


def add(query=""):
    if not active():
        return play(query)
    tracks, what = find(query)
    if not tracks:
        return f"Nothing added: {what}."
    with _lock:
        _state["queue"].extend(tracks)
    return f"Added {what} to the end of the queue."


def pause():
    if not active():
        return "Nothing is playing."
    with _lock:
        _state["paused"] = True
    return f"Paused {_name(current())}."


def resume():
    if not active():
        return "Nothing is paused. To start something, play it."
    with _lock:
        _state["paused"] = False
    return f"Playing {_name(current())} again."


def skip():
    if not active():
        return "Nothing is playing."
    if not _step(1):
        stop()
        return "That was the last song: the music has stopped."
    return f"Now playing {_name(current())}."


def back():
    if not active():
        return "Nothing is playing."
    if _state["frames"] / RATE > RESTART_AFTER or _state["pos"] == 0:
        _step(0)
        return f"Started {_name(current())} again."
    _step(-1)
    return f"Back to {_name(current())}."


def stop():
    was = current()
    _close()
    return f"Stopped {_name(was)}." if was else "Nothing was playing."


def set_volume(level):
    try:
        level = max(0, min(100, int(level)))
    except (TypeError, ValueError):
        return "Ask the user what volume they want, 0 to 100."
    config.save_setting("music.volume", level)
    return f"Music volume {level}%."


def nudge(by):
    return set_volume(volume() + by)


def set_repeat(on):
    with _lock:
        _state["repeat"] = bool(on)
    return "The queue will start over when it ends." if on else "Repeat is off."


def status():
    t = current()
    if t is None:
        return "Nothing is playing." + (f" (Last problem: {_state['error']})" if _state["error"] else "")
    with _lock:
        left = len(_state["queue"]) - _state["pos"] - 1
        at = _state["frames"] // RATE
    state = "paused" if _state["paused"] else "playing"
    return (f"{state.title()}: {_name(t)}" + (f", from {t['album']}" if t["album"] else "")
            + f" ({at // 60}:{at % 60:02d} in). {left} more in the queue"
            + (", on repeat" if _state["repeat"] else "") + f". Volume {volume()}%.")


def library():
    tracks = scan()
    if not tracks:
        return f"There's no music in {folder()}."
    artists = sorted({t["artist"] for t in tracks if t["artist"]}, key=str.lower)
    top = sorted({os.path.dirname(t["rel"]).split(os.sep)[0] for t in tracks if os.sep in t["rel"]}, key=str.lower)
    out = f"{len(tracks)} songs in {folder()}."
    if artists:
        out += f" Artists ({len(artists)}): " + ", ".join(artists[:40]) + (" ..." if len(artists) > 40 else "")
    if top:
        out += " Folders: " + ", ".join(top[:30]) + (" ..." if len(top) > 30 else "")
    return out


def describe():
    """A line for her prompt (mind/situation.py)."""
    t = current()
    if t is None:
        return ""
    return f"{'Paused' if _state['paused'] else 'Playing'} from the music folder: {_name(t)}"


def on_status(status):
    """The status line changed (ui.set_status): duck under her voice and
    while she's listening."""
    s = str(status or "").lower()
    stage = ("recording" if "record" in s else "listening" if "listen" in s
             else "speaking" if "speak" in s else "")
    _state["stage"] = stage

