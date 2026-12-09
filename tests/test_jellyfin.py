"""The Jellyfin plugin (plugins/jellyfin.py) against a stand-in Jellyfin
server: players that react to commands the way a real app does, a small
library with a show, a movie part watched, an album and an artist.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402  (first: no real servers)

import config  # noqa: E402
from plugins import jellyfin  # noqa: E402

T = jellyfin.TICKS
ME, FRIEND = "u-ryan", "u-friend"
ITEMS = {
    "s1": {"Id": "s1", "Name": "Frieren", "Type": "Series", "ProductionYear": 2023},
    "e1": {"Id": "e1", "Name": "The Journey's End", "Type": "Episode", "SeriesName": "Frieren", "SeriesId": "s1",
           "ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": 1440 * T, "UserData": {"Played": True}},
    "e2": {"Id": "e2", "Name": "It Didn't Have to Be Magic", "Type": "Episode", "SeriesName": "Frieren",
           "SeriesId": "s1", "ParentIndexNumber": 1, "IndexNumber": 2, "RunTimeTicks": 1440 * T, "UserData": {}},
    "e3": {"Id": "e3", "Name": "Killing Magic", "Type": "Episode", "SeriesName": "Frieren", "SeriesId": "s1",
           "ParentIndexNumber": 1, "IndexNumber": 3, "RunTimeTicks": 1440 * T, "UserData": {},
           "MediaStreams": [{"Type": "Audio", "Index": 1, "Language": "jpn", "DisplayTitle": "Japanese", "IsDefault": True},
                            {"Type": "Audio", "Index": 2, "Language": "eng", "DisplayTitle": "English"},
                            {"Type": "Subtitle", "Index": 3, "Language": "eng", "DisplayTitle": "English", "IsDefault": True},
                            {"Type": "Subtitle", "Index": 4, "Language": "spa", "DisplayTitle": "Spanish"}]},
    "m1": {"Id": "m1", "Name": "The Matrix", "Type": "Movie", "ProductionYear": 1999, "RunTimeTicks": 8160 * T,
           "UserData": {"PlaybackPositionTicks": 2700 * T}, "Overview": "A hacker learns the truth."},
    "a1": {"Id": "a1", "Name": "Discovery", "Type": "MusicAlbum", "AlbumArtist": "Daft Punk"},
    "t1": {"Id": "t1", "Name": "One More Time", "Type": "Audio", "Album": "Discovery", "Artists": ["Daft Punk"],
           "ParentId": "a1", "IndexNumber": 1},
    "t2": {"Id": "t2", "Name": "Aerodynamic", "Type": "Audio", "Album": "Discovery", "Artists": ["Daft Punk"],
           "ParentId": "a1", "IndexNumber": 2},
    "ar1": {"Id": "ar1", "Name": "Daft Punk", "Type": "MusicArtist"},
}


class Jellyfin:
    """The server: sessions that act on what they're sent."""

    def __init__(self, deaf=False):
        self.deaf = deaf               # a player that ignores everything (asleep, in a menu)
        self.calls = []
        self.messages = []
        self.sessions = [
            {"Id": "tv", "UserId": ME, "UserName": "ryan", "DeviceName": "Samsung TV", "DeviceId": "d-tv",
             "Client": "Jellyfin for Tizen", "SupportsRemoteControl": True, "PlayState": {"VolumeLevel": 40},
             "Capabilities": {"SupportedCommands": ["SetVolume", "VolumeUp", "VolumeDown", "Mute", "Unmute",
                                                    "SetSubtitleStreamIndex", "SetAudioStreamIndex",
                                                    "DisplayMessage", "GoHome"]}},
            {"Id": "phone", "UserId": ME, "UserName": "ryan", "DeviceName": "Pixel 8", "DeviceId": "d-ph",
             "Client": "Jellyfin Android", "SupportsRemoteControl": True, "PlayState": {},
             "Capabilities": {"SupportedCommands": ["DisplayMessage"]}},
            {"Id": "away", "UserId": FRIEND, "UserName": "dave", "DeviceName": "Dave's TV", "DeviceId": "d-dave",
             "Client": "Jellyfin Web", "SupportsRemoteControl": True, "PlayState": {},
             "NowPlayingItem": dict(ITEMS["m1"])},
            {"Id": "dash", "UserId": ME, "UserName": "ryan", "DeviceName": "Firefox", "DeviceId": "d-ff",
             "Client": "Jellyfin Web", "SupportsRemoteControl": False, "PlayState": {}},
        ]

    def session(self, sid):
        return next(s for s in self.sessions if s["Id"] == sid)

    def answer(self, method, path, q, body):
        self.calls.append((method, path, q, body))
        one = lambda k: (q.get(k) or [None])[0]  # noqa: E731
        if path == "/System/Info/Public":
            return {"ServerName": "UnraidTower", "Version": "10.10.7"}
        if path == "/Users":
            return [{"Id": FRIEND, "Name": "dave", "Policy": {"IsAdministrator": False}},
                    {"Id": ME, "Name": "ryan", "Policy": {"IsAdministrator": True}}]
        if path == "/Sessions":
            return self.sessions
        if path == "/Items":
            items = list(ITEMS.values())
            if one("ids"):
                items = [ITEMS[i] for i in one("ids").split(",") if i in ITEMS]
            if one("searchTerm"):
                w = one("searchTerm").lower()
                items = [i for i in items if w in i["Name"].lower()]
            if one("includeItemTypes"):
                items = [i for i in items if i["Type"] in one("includeItemTypes").split(",")]
            if one("parentId"):
                items = [i for i in items if i.get("ParentId") == one("parentId")]
            if one("artistIds"):
                items = [i for i in items if i["Type"] == "Audio"]
            if one("filters") == "IsUnplayed":
                items = [i for i in items if not (i.get("UserData") or {}).get("Played")]
            if one("filters") == "IsResumable":
                items = [i for i in items if (i.get("UserData") or {}).get("PlaybackPositionTicks")]
            return {"Items": items}
        if path == "/Shows/NextUp":
            return {"Items": [ITEMS["e2"]]}
        if path == "/Shows/s1/Episodes":
            eps = [ITEMS[k] for k in ("e1", "e2", "e3")]
            if one("season"):
                eps = [e for e in eps if e["ParentIndexNumber"] == int(one("season"))]
            return {"Items": eps}
        if self.deaf and path.startswith("/Sessions/"):
            return None
        parts = path.split("/")
        if len(parts) >= 4 and parts[1] == "Sessions":
            s = self.session(parts[2])
            ps = s.setdefault("PlayState", {})
            if parts[3] == "Playing" and len(parts) == 4:
                first = one("itemIds").split(",")[0]
                s["NowPlayingItem"] = dict(ITEMS[first])
                ps.update(PositionTicks=int(one("startPositionTicks") or 0), IsPaused=False)
                s["Queue"] = one("itemIds").split(",")
            elif parts[3] == "Playing":
                cmd = parts[4]
                if cmd == "Pause":
                    ps["IsPaused"] = True
                elif cmd == "Unpause":
                    ps["IsPaused"] = False
                elif cmd == "Stop":
                    s.pop("NowPlayingItem", None)
                elif cmd == "NextTrack":
                    queue = s.get("Queue") or []
                    cur = s["NowPlayingItem"]["Id"]
                    if cur in queue and queue.index(cur) + 1 < len(queue):
                        s["NowPlayingItem"] = dict(ITEMS[queue[queue.index(cur) + 1]])
                elif cmd == "Seek":
                    ps["PositionTicks"] = int(one("seekPositionTicks"))
            elif parts[3] == "Command":
                name, args = body["Name"], body.get("Arguments") or {}
                if name == "SetVolume":
                    ps["VolumeLevel"] = int(args["Volume"])
                elif name == "VolumeUp":
                    ps["VolumeLevel"] = min(100, ps.get("VolumeLevel", 50) + 2)
                elif name == "SetSubtitleStreamIndex":
                    ps["SubtitleStreamIndex"] = int(args["Index"])
                elif name == "SetAudioStreamIndex":
                    ps["AudioStreamIndex"] = int(args["Index"])
            elif parts[3] == "Message":
                self.messages.append(body)
            return None
        return None


class Case(unittest.TestCase):
    deaf = False
    key_refused = True        # the server refuses session commands from an API key (as some versions have)
    credentials = {"username": "ryan", "password": "hunter2"}

    def sign_in(self, data):
        with open(self.creds, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def setUp(self):
        self.jf = Jellyfin(deaf=self.deaf)
        jf, case = self.jf, self

        class Handler(BaseHTTPRequestHandler):
            def _go(self, method):
                u = urlparse(self.path)
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else None
                auth = self.headers.get("Authorization") or ""
                if u.path == "/Users/AuthenticateByName":
                    if 'DeviceId="' not in auth or body != {"Username": "ryan", "Pw": "hunter2"}:
                        self.send_response(401)
                        self.end_headers()
                        return
                    out = {"AccessToken": "user-token", "User": {"Id": ME, "Name": "ryan"}}
                elif 'Token="user-token"' not in auth and 'Token="secret-key"' not in auth:
                    self.send_response(401)
                    self.end_headers()
                    return
                elif case.key_refused and 'Token="secret-key"' in auth and method == "POST" and u.path.startswith("/Sessions/"):
                    # the 10.9.0-10.9.2 bug: a session command from an API key found no user
                    data = b"Guid can't be empty (Parameter 'id')"
                    self.send_response(500)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                else:
                    out = jf.answer(method, u.path, parse_qs(u.query), body)
                data = b"" if out is None else json.dumps(out).encode()
                self.send_response(200 if data else 204)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._go("GET")

            def do_POST(self):
                self._go("POST")

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        FAKE.append(url)
        self.addCleanup(FAKE.remove, url)
        self.settings = {"url": url + "/"}
        p = mock.patch.object(config, "plugin_settings", side_effect=lambda name: dict(self.settings))
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("JELLYFIN_API_KEY", None)
        self.creds = os.path.join(tempfile.mkdtemp(), "jellyfin.json")
        self.sign_in(self.credentials)
        where = mock.patch.object(jellyfin, "CREDENTIALS_FILE", self.creds)
        where.start()
        self.addCleanup(where.stop)
        for name in ("CHECK_SECONDS", "REACT_SECONDS"):
            fast = mock.patch.object(jellyfin, name, 1.5)
            fast.start()
            self.addCleanup(fast.stop)
        self.addCleanup(jellyfin.stop)
        ok, msg = jellyfin.start()
        self.assertTrue(ok, msg)


class Starting(Case):
    def test_it_finds_the_admin_and_counts_players(self):
        self.assertIn("as ryan", jellyfin.start()[1])
        self.assertIn("3 players open", jellyfin.start()[1])          # the dashboard tab can't be controlled

    def test_a_wrong_password_and_no_sign_in(self):
        jellyfin.stop()
        self.sign_in({"username": "ryan", "password": "nope"})
        ok, msg = jellyfin.start()
        self.assertFalse(ok)
        self.assertIn("didn't accept the username and password", msg)
        self.sign_in({})
        self.assertFalse(jellyfin.available())
        self.assertIn('"username"', jellyfin.why_unavailable())

    def test_signed_out_signs_in_again(self):
        jellyfin._token = "stale"
        self.assertIn("Playing", jellyfin.play("frieren", where="tv"))
        self.assertEqual(jellyfin._token, "user-token")


class ApiKeyOnly(Case):
    """An API key alone, on a server that refuses its session commands: the
    library works, and a command says what the server said and what to do."""
    credentials = {"api_key": "secret-key"}

    def test_a_named_user_and_one_that_isnt_there(self):
        self.settings["user"] = "dave"
        self.assertIn("as dave", jellyfin.start()[1])
        self.settings["user"] = "nobody"
        ok, msg = jellyfin.start()
        self.assertFalse(ok)
        self.assertIn("ryan", msg)

    def test_the_library_works_and_remote_control_says_why_not(self):
        self.assertIn("with the API key", jellyfin.start()[1])
        self.assertIn("A hacker", jellyfin.find("search", "matrix"))
        out = jellyfin._tool(jellyfin.play)(what="frieren", where="tv")
        self.assertIn("refused that command from the API key: HTTP 500", out)
        self.assertIn("Guid can't be empty", out)
        self.assertIn("username and password", out)

    def test_a_wrong_key(self):
        jellyfin.stop()
        self.sign_in({"api_key": "wrong"})
        self.assertEqual(jellyfin.start(), (False, "Jellyfin refused the API key"))

    def test_off_means_off(self):
        jellyfin.stop()
        run = jellyfin._tool(jellyfin.play)
        self.assertIn("/jellyfin on", run(what="Frieren"))


class ApiKeyWorks(Case):
    """A server that takes session commands from an API key: the key does it all."""
    credentials = {"api_key": "secret-key"}
    key_refused = False

    def test_play_and_pause_with_the_key(self):
        self.assertIn("Playing Frieren S1E2", jellyfin.play("frieren", where="tv"))
        self.assertEqual(jellyfin._token, "")
        self.assertIn("paused", jellyfin.control("pause", where="tv"))


class KeyThenSignIn(Case):
    """A key and a sign-in: the key first, and the sign-in once the server refuses a command from it."""
    credentials = {"api_key": "secret-key", "username": "ryan", "password": "hunter2"}

    def test_the_key_is_used_until_refused(self):
        self.assertEqual(jellyfin._token, "")
        self.assertIn("with the API key", jellyfin.start()[1])
        self.assertIn("Playing Frieren S1E2", jellyfin.play("frieren", where="tv"))
        self.assertEqual(jellyfin._token, "user-token")          # fell back, and stays signed in


class Playing(Case):
    def test_a_show_plays_its_next_episode_on_the_named_tv(self):
        out = jellyfin.play("frieren", where="the samsung tv")
        self.assertIn("Playing Frieren S1E2", out)
        self.assertEqual(self.jf.session("tv")["NowPlayingItem"]["Id"], "e2")

    def test_a_named_episode(self):
        out = jellyfin.play("Frieren", where="Samsung", season=1, episode=3)
        self.assertIn("S1E3", out)
        self.assertIn("doesn't", jellyfin.play("Frieren", where="Samsung", season=1, episode=9).replace("has no", "doesn't"))

    def test_the_way_the_model_asks_for_an_episode(self):
        # what came up live: the show's name as an "episode", and "Show S1E3 Title" in one string
        self.assertIn("S1E3", jellyfin.play("Frieren", where="Samsung", kind="episode", season=1, episode=3))
        self.assertIn("S1E3", jellyfin.play("Frieren S1E3 Killing Magic", where="Samsung", kind="episode"))
        self.assertIn("S1E3", jellyfin.play("Killing Magic", where="Samsung", kind="episode"))
        self.assertIn("as an episode", jellyfin.play("nothing like this", where="Samsung", kind="episode"))

    def test_a_movie_picks_up_where_it_stopped_unless_asked_not_to(self):
        self.assertIn("from 45:00", jellyfin.play("the matrix", where="tv"))
        self.assertEqual(self.jf.session("tv")["PlayState"]["PositionTicks"], 2700 * T)
        self.assertNotIn("from 45:00", jellyfin.play("the matrix", where="tv", from_start=True))
        self.assertEqual(self.jf.session("tv")["PlayState"]["PositionTicks"], 0)

    def test_an_album_sends_its_tracks_in_order(self):
        out = jellyfin.play("Discovery", where="tv")
        self.assertIn("2 tracks", out)
        self.assertEqual(self.jf.session("tv")["Queue"], ["t1", "t2"])

    def test_the_tv_is_mine_not_a_friends(self):
        self.assertIn("Samsung TV", jellyfin.play("frieren", where="the tv"))
        self.assertEqual(self.jf.session("away")["NowPlayingItem"]["Id"], "m1")   # dave still on his film

    def test_not_named_with_two_of_mine_open_asks_which(self):
        out = jellyfin.play("frieren")
        self.assertIn("say which", out)
        self.assertNotIn("Dave", out)                                   # someone else's never offered

    def test_a_default_player(self):
        self.settings["default_player"] = "Samsung TV"
        self.assertIn("Samsung TV", jellyfin.play("frieren"))

    def test_your_own_names_for_players(self):
        self.settings["players"] = {"Living Room": "Samsung TV"}
        self.assertIn("Samsung TV", jellyfin.play("frieren", where="living room"))
        self.assertIn("Samsung TV", jellyfin.play("frieren", where="the living room tv"))

    def test_two_things_with_one_name_ask(self):
        ITEMS["m2"] = {"Id": "m2", "Name": "The Matrix", "Type": "Movie", "ProductionYear": 2031}
        self.addCleanup(ITEMS.pop, "m2")
        out = jellyfin.play("the matrix", where="tv")
        self.assertIn("ask which", out)
        self.assertIn("1999", out)
        self.assertIn("2031", out)

    def test_no_such_player_or_title(self):
        self.assertIn("no open player matches", jellyfin.play("frieren", where="bedroom"))
        self.assertIn("Nothing in the Jellyfin library", jellyfin.play("Totoro", where="tv"))

    def test_any_movie_picks_one_unwatched(self):
        out = jellyfin.play("any movie", where="tv")
        self.assertIn("picked at random", out)
        self.assertEqual(self.jf.session("tv")["NowPlayingItem"]["Type"], "Movie")
        self.assertIn("picked at random", jellyfin.play("movie", where="tv"))
        self.assertIn("Frieren", jellyfin.play("something", where="tv", kind="show"))

    def test_queued(self):
        out = jellyfin.play("One More Time", where="tv", when="next")
        self.assertIn("Queued", out)
        call = [c for c in self.jf.calls if c[1] == "/Sessions/tv/Playing"][-1]
        self.assertEqual(call[2]["playCommand"], ["PlayNext"])


class Controlling(Case):
    def setUp(self):
        super().setUp()
        jellyfin.play("frieren", where="Samsung TV", season=1, episode=3)

    def test_pause_and_resume_find_the_one_thats_playing(self):
        self.assertIn("paused", jellyfin.control("pause"))
        self.assertTrue(self.jf.session("tv")["PlayState"]["IsPaused"])
        self.assertFalse(self.jf.session("away")["PlayState"].get("IsPaused"))     # dave's film untouched
        self.assertIn("playing", jellyfin.control("resume"))

    def test_seek_forward_and_to_a_time(self):
        jellyfin.control("seek", value="12:30")
        self.assertEqual(self.jf.session("tv")["PlayState"]["PositionTicks"], 750 * T)
        jellyfin.control("forward", value="2m")
        self.assertEqual(self.jf.session("tv")["PlayState"]["PositionTicks"], 870 * T)
        jellyfin.control("rewind")
        self.assertEqual(self.jf.session("tv")["PlayState"]["PositionTicks"], 840 * T)
        self.assertIn("isn't a time", jellyfin.control("seek", value="soon"))

    def test_volume_and_what_an_app_wont_take(self):
        self.assertIn("now 25", jellyfin.control("volume", value="25"))
        self.assertIn("now 27", jellyfin.control("volume", value="up"))
        self.assertIn("doesn't take SetVolume", jellyfin.control("volume", where="pixel", value="10"))

    def test_subtitles_and_audio_by_language(self):
        self.assertIn("Spanish", jellyfin.control("subtitles", value="spanish"))
        self.assertEqual(self.jf.session("tv")["PlayState"]["SubtitleStreamIndex"], 4)
        self.assertIn("off", jellyfin.control("subtitles", value="off"))
        self.assertEqual(self.jf.session("tv")["PlayState"]["SubtitleStreamIndex"], -1)
        self.assertIn("English", jellyfin.control("audio", value="eng"))
        self.assertIn("It has", jellyfin.control("subtitles", value="klingon"))

    def test_a_message_on_screen(self):
        jellyfin.control("message", value="Dinner's ready")
        self.assertEqual(self.jf.messages[-1]["Text"], "Dinner's ready")

    def test_next_with_nothing_queued(self):
        self.assertIn("nothing queued", jellyfin.control("next"))

    def test_stop_and_nothing_playing(self):
        self.assertIn("nothing playing", jellyfin.control("stop"))
        self.assertIn("nothing is playing", jellyfin.control("pause", where="Samsung"))


class Deaf(Case):
    """A player that takes the command and does nothing: she must not say it worked."""
    deaf = True

    def test_play_and_pause_say_it_didnt_react(self):
        self.assertIn("hasn't started", jellyfin.play("frieren", where="tv"))
        self.jf.deaf = False
        jellyfin.play("frieren", where="tv")
        self.jf.deaf = True
        self.assertIn("didn't react", jellyfin.control("pause", where="tv"))


class Finding(Case):
    def test_lists(self):
        self.assertIn("Frieren S1E2", jellyfin.find("next_up"))
        self.assertIn("stopped at 45:00", jellyfin.find("continue"))
        self.assertIn("A hacker", jellyfin.find("search", "matrix"))
        out = jellyfin.find("playing")
        self.assertIn("Dave's TV", out)          # what's playing anywhere is fine to see
        self.assertNotIn("Firefox", out)

    def test_times(self):
        self.assertEqual(jellyfin.parse_time("1:02:03"), 3723 * T)
        self.assertEqual(jellyfin.parse_time("+30", 100 * T), 130 * T)
        self.assertEqual(jellyfin.parse_time("-5m", 100 * T), 0)
        self.assertIsNone(jellyfin.parse_time("later"))


if __name__ == "__main__":
    unittest.main()
