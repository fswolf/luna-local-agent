"""Music: her own player for the user's music folder (life/musicplayer.py).

One tool, an action each, the way control_audio is: "play some Daft
Punk", "skip", "turn the music down", "what's playing?", "what music do
I have?". control_audio still runs other players (Spotify, a browser
tab); while her player has a song loaded, its pause and skip reach hers.
"""
from life import musicplayer

from . import tool

_ACTIONS = ("play", "queue", "pause", "resume", "next", "previous", "stop", "louder", "quieter",
            "set_volume", "repeat", "status", "library")


# Named music_player, not music: the follow-through (llm/second_look.py)
# reads a tool's name in her thinking as a plan to call it, and "music is
# playing" in her notes made a reminder turn call it (2026-12-03).
@tool(
    "music_player",
    "Play music from the user's own music folder, and control it: play a song, an artist, an "
    "album or a folder by name, or anything at all (shuffled); add to the queue; pause, resume, "
    "skip, go back, stop; the music's volume; what's playing; what music they have. Use it "
    "whenever they ask you to put music on or change it. Never claim a song is playing without it.",
    {
        "action": {"type": "string", "enum": list(_ACTIONS),
                   "description": "What to do. 'library' lists the artists and folders there are; "
                                  "'previous' restarts the song if it's a few seconds in."},
        "query": {"type": "string",
                  "description": "For play and queue: a song, artist, album or folder, in the user's words. "
                                 "Leave it empty to play everything, shuffled."},
        "shuffle": {"type": "boolean", "description": "For play: shuffle what was found."},
        "level": {"type": "integer", "description": "For set_volume: 0 to 100."},
        "on": {"type": "boolean", "description": "For repeat: true starts the queue over when it ends."},
    },
    required=("action",),
    available=musicplayer.available,
    why=musicplayer.why_unavailable,
)
def _music(action, query="", shuffle=None, level=None, on=True):
    action = str(action or "").strip().lower()
    run = {
        "play": lambda: musicplayer.play(query, shuffle),
        "queue": lambda: musicplayer.add(query),
        "pause": musicplayer.pause,
        "resume": musicplayer.resume,
        "next": musicplayer.skip,
        "previous": musicplayer.back,
        "stop": musicplayer.stop,
        "louder": lambda: musicplayer.nudge(10),
        "quieter": lambda: musicplayer.nudge(-10),
        "set_volume": lambda: musicplayer.set_volume(level) if level is not None
        else "Ask the user what volume they want - no level was given.",
        "repeat": lambda: musicplayer.set_repeat(on),
        "status": musicplayer.status,
        "library": musicplayer.library,
    }.get(action)
    if run is None:
        return f"No music action called {action!r}. Try: {', '.join(_ACTIONS)}"
    return run()
