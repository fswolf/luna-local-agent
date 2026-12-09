# Jellyfin (TV remote)

Luna can play and control what's on your TVs through your own
[Jellyfin](https://jellyfin.org) media server:

> "Play the next episode of Frieren on the Samsung TV."
> "Pause the TV." "Skip ahead two minutes." "Subtitles off."
> "Put on some Daft Punk." "What's playing?"

Jellyfin keeps track of every app connected to it (the Jellyfin app on a
TV, your phone, a browser tab) and can tell one to play something, pause,
seek or change the volume. The `jellyfin` plugin gives Luna that remote.
The library side is there so "play X" can find X.

## Setting it up

1. **Make an API key.** In Jellyfin: Dashboard, API Keys, **+**, name it
   Luna, and copy the key.
2. **Put it outside the repo**, in `~/.config/ai-voice/jellyfin.json`:

   ```
   {"api_key": "your-key-here"}
   ```

   (or set `JELLYFIN_API_KEY` in the environment).
3. **Point Luna at the server** in the settings page's Jellyfin section,
   or in config.json, then `/jellyfin on`:

   ```
   "jellyfin": {
       "enabled": true,
       "url": "http://192.168.1.50:8096",
       "user": "",
       "default_player": "",
       "players": {},
       "results": 8
   }
   ```

`/jellyfin` shows the server, the user and every player that's open right
now. `/jellyfin devices` lists what each one is playing.

## What she can do

| Tool | What it does |
|---|---|
| `jellyfin_play` | Plays a show (its next unwatched episode, or the season and episode you name), a movie (from where it was stopped, unless you say from the start), an album in order, an artist (shuffled), a song or a playlist. Can queue it to play next or last instead |
| `jellyfin_control` | Pause, resume, toggle, stop, next, previous, seek to a time, forward or rewind (30 seconds unless you say), volume (0 to 100, up, down), mute and unmute, subtitles (off, on, or a language), the audio track by language, a message shown on the screen, or back to the app's home screen |
| `jellyfin_find` | Searches the library, and lists next up, continue watching, recently added, and what's playing on which player |

Nothing asks first: playing something on the TV is like switching a
light.

**Every change is checked.** After she sends a command she watches the
player for a few seconds. If the TV didn't start playing, pause or move
(the app is asleep, in a menu that ignores remote control, or closed),
she says so rather than that it worked.

## Which player

Jellyfin names every connection by its account, device and app, like
"Samsung TV (Jellyfin for Tizen, ryan)". Luna picks the player like this:

1. **You named one:** "the Samsung TV", "living room", "my phone". Your own
   names come first (`players`, like `{"living room": "Samsung TV"}`),
   then the device's name and the app's. A tie goes to a player signed in
   as you.
2. **You didn't:** the one of yours that's playing something. If none is,
   `default_player`. If you only have one open, that one.
3. **Otherwise she asks** which, and lists them.

When you don't name a player, she only looks at players signed in as
`user`, so someone else watching from your server (a friend in another
house) never gets paused by "pause the TV". She can still control theirs
if you name it.

`user` is whose "next up", "continue watching" and watched marks she
uses. Empty means the first admin account.

## What it can't do

- **Switch a TV on.** The Jellyfin app has to be open on it. With
  [Home Assistant](home.md) she can turn the TV on first, if your TV
  shows up there.
- **Command every app.** Jellyfin's web app, its Android TV app, the
  Samsung (Tizen) and LG apps and Jellyfin Media Player take every
  command. Some others only take play and pause. When an app doesn't take
  something (volume, often), she says which app refused.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `plugins.jellyfin.enabled` | `false` | Connect at startup |
| `plugins.jellyfin.url` | `http://localhost:8096` | Your Jellyfin server |
| `plugins.jellyfin.user` | empty (first admin) | Whose next up and watched marks to use |
| `plugins.jellyfin.default_player` | empty | The player to use when none is named and nothing is playing |
| `plugins.jellyfin.players` | `{}` | Your own names for players |
| `plugins.jellyfin.results` | `8` | How many library results she gets (1 to 25) |

The code is `plugins/jellyfin.py`; the tests run it against a stand-in
Jellyfin server whose players react to commands (`tests/test_jellyfin.py`).
