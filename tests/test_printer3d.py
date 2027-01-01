"""The 3D printer plugin (plugins/printer3d.py), against small Moonraker,
OctoPrint and PrusaLink servers on this machine: nothing else is touched."""
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402  (first: no real servers)

from plugins import printer3d as p3  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"x" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100


class Fake:
    """An HTTP server on 127.0.0.1. routes: path (with query) -> (status, body, headers) or a function."""

    def __init__(self, routes, key="", digest=None):
        self.routes, self.key, self.digest, self.asked = routes, key, digest, []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                fake.asked.append((self.path, dict(self.headers)))
                if fake.key and self.headers.get("X-Api-Key") != fake.key:
                    return self._send(403, b"{}")
                if fake.digest and not fake._digest_ok(self):
                    return self._send(401, b"", {"WWW-Authenticate":
                                      'Digest realm="Printer API", nonce="abc123", qop="auth", algorithm=MD5'})
                got = fake.routes.get(self.path) or fake.routes.get(self.path.split("?")[0])
                if callable(got):
                    got = got()
                if got is None:
                    return self._send(404, b"{}")
                status, body = got[0], got[1]
                self._send(status, body if isinstance(body, bytes) else json.dumps(body).encode())

            def _send(self, status, body, headers=None):
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        FAKE.append(self.url)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _digest_ok(self, req):
        h = req.headers.get("Authorization", "")
        if not h.startswith("Digest "):
            return False
        f = {k: a or b for k, a, b in re.findall(r'(\w+)=(?:"([^"]*)"|([^,\s]*))', h)}
        user, password = self.digest
        md5 = lambda s: hashlib.md5(s.encode()).hexdigest()  # noqa: E731
        ha1 = md5(f"{user}:{f.get('realm')}:{password}")
        ha2 = md5(f"GET:{f.get('uri')}")
        want = md5(f"{ha1}:{f.get('nonce')}:{f.get('nc')}:{f.get('cnonce')}:auth:{ha2}")
        return f.get("username") == user and f.get("response") == want

    def close(self):
        if self.url in FAKE:
            self.server.shutdown()
            self.server.server_close()
            FAKE.remove(self.url)


def klipper(state="printing", progress=0.5, duration=3600, message="", hooks="ready"):
    return {"result": {"status": {
        "webhooks": {"state": hooks, "state_message": "MCU 'mcu' shutdown: Timer too close" if hooks == "shutdown" else ""},
        "print_stats": {"state": state, "filename": "parts/benchy_0.2mm.gcode", "print_duration": duration,
                        "message": message},
        "display_status": {"progress": progress}, "virtual_sdcard": {"progress": progress},
        "extruder": {"temperature": 214.6, "target": 215.0},
        "heater_bed": {"temperature": 60.1, "target": 60.0}}}}


class Moonraker(Fake):
    def __init__(self, **kw):
        self.now = klipper(**kw)
        super().__init__({
            "/server/info": (200, {"result": {"klippy_state": "ready"}}),
            "/printer/info": (200, {"result": {"hostname": "voron"}}),
            "/printer/objects/query": lambda: (200, self.now),
            "/server/files/metadata": (200, {"result": {"estimated_time": 9000}}),
            "/server/webcams/list": lambda: (200, {"result": {"webcams": [
                {"name": "cam", "enabled": True, "snapshot_url": "/webcam/?action=snapshot"}]}}),
            "/webcam/": (200, JPEG),
        })


def octo_job(state="Printing", completion=40.0):
    return {"job": {"file": {"name": "ender_cube.gcode", "display": "ender_cube.gcode"}},
            "progress": {"completion": completion, "printTime": 1200, "printTimeLeft": 1800},
            "state": state}


class OctoPrint(Fake):
    def __init__(self, snapshot="http://127.0.0.1:{port}/?action=snapshot"):
        self.job = octo_job()
        self.snapshot = snapshot
        super().__init__({
            "/server/info": (404, {}),
            "/api/version": (200, {"api": "0.1", "server": "1.10.3", "text": "OctoPrint 1.10.3"}),
            "/api/job": lambda: (200, self.job),
            "/api/printer": (200, {"temperature": {"tool0": {"actual": 200.2, "target": 200},
                                                   "bed": {"actual": 55, "target": 55}}}),
            "/api/settings": lambda: (200, {"webcam": {"snapshotUrl": self.snapshot.format(port=self.port)}}),
            "/": (200, JPEG),
        }, key="OCTOKEY")


def prusa_status(state="PRINTING", progress=91.0):
    return {"printer": {"state": state, "temp_nozzle": 209.9, "target_nozzle": 210.0,
                        "temp_bed": 60.0, "target_bed": 60.0},
            "job": {"id": 297, "progress": progress, "time_remaining": 600, "time_printing": 7718}}


class PrusaLink(Fake):
    def __init__(self, **kw):
        self.now = prusa_status()
        super().__init__({
            "/server/info": (404, {}),
            "/api/version": (200, {"api": "2.0.0", "server": "2.1.2", "text": "PrusaLink", "nozzle_diameter": 0.4}),
            "/api/v1/status": lambda: (200, self.now),
            "/api/v1/job": (200, {"id": 297, "file": {"name": "SPOOL~1.BGC", "display_name": "spool_holder.bgcode"}}),
            "/api/v1/cameras/snap": (200, PNG),
        }, **kw)


def entry(name, url, **extra):
    return p3._printer(name, {"url": url, **extra})


class Reading(unittest.TestCase):
    def tearDown(self):
        for f in getattr(self, "fakes", []):
            f.close()

    def fake(self, f):
        self.fakes = getattr(self, "fakes", []) + [f]
        return f

    def test_klipper_found_and_read(self):
        m = self.fake(Moonraker())
        p = entry("voron", m.url)
        r = p3.read(p)
        self.assertEqual(p["kind"], "moonraker")
        self.assertEqual((r["state"], r["file"], r["progress"]), ("printing", "benchy 0.2mm", 50.0))
        self.assertEqual(r["left"], 3600)                   # past 10%: from how far through the file it is
        self.assertEqual(r["nozzle"], (214.6, 215.0))

    def test_klipper_early_uses_the_slicers_estimate(self):
        m = self.fake(Moonraker(progress=0.05, duration=400))
        r = p3.read(entry("voron", m.url))
        self.assertEqual(r["left"], 9000 - 400)

    def test_klipper_shut_down(self):
        m = self.fake(Moonraker(hooks="shutdown"))
        r = p3.read(entry("voron", m.url))
        self.assertEqual(r["state"], "failed")
        self.assertIn("Timer too close", r["message"])

    def test_octoprint_needs_its_key(self):
        o = self.fake(OctoPrint())
        with self.assertRaises(p3.Cant) as got:
            p3.read(entry("ender", o.url))
        self.assertIn("API key", str(got.exception))
        p = entry("ender", o.url, key="OCTOKEY")
        r = p3.read(p, full=True)
        self.assertEqual(p["kind"], "octoprint")
        self.assertEqual((r["state"], r["file"], r["progress"], r["left"]), ("printing", "ender cube", 40.0, 1800))
        self.assertEqual(r["bed"], (55, 55))
        with self.assertRaises(p3.Cant) as got:
            p3.read(entry("ender", o.url, key="WRONG"))
        self.assertIn("refused the API key", str(got.exception))

    def test_prusalink_by_key_and_by_password(self):
        k = self.fake(PrusaLink(key="PKEY"))
        p = entry("mk4", k.url, key="PKEY")
        r = p3.read(p)
        self.assertEqual(p["kind"], "prusalink")
        self.assertEqual((r["state"], r["file"], r["left"]), ("printing", "spool holder", 600))
        d = self.fake(PrusaLink(digest=("maker", "s3cret")))
        p = entry("mk3", d.url, user="maker", password="s3cret")
        self.assertEqual(p3.read(p)["state"], "printing")
        with self.assertRaises(p3.Cant):
            p3.read(entry("mk3", d.url, user="maker", password="nope"))

    def test_nothing_there(self):
        with self.assertRaises(p3.Cant) as got:
            p3.read(entry("gone", "http://127.0.0.1:9"))
        self.assertIn("isn't Klipper, OctoPrint or PrusaLink", str(got.exception))


class Camera(unittest.TestCase):
    def tearDown(self):
        for f in getattr(self, "fakes", []):
            f.close()

    def test_each_kind_finds_its_camera(self):
        m, o, k = Moonraker(), OctoPrint(), PrusaLink()
        self.fakes = [m, o, k]
        self.assertEqual(p3.snapshot(entry("voron", m.url)), (JPEG, "jpg"))
        self.assertEqual(p3.snapshot(entry("ender", o.url, key="OCTOKEY")), (JPEG, "jpg"))
        self.assertEqual(p3.snapshot(entry("mk4", k.url)), (PNG, "png"))

    def test_localhost_camera_is_the_printers_machine(self):
        p = {"url": "http://192.168.0.40", "name": "x"}
        self.assertEqual(p3._local_to_printer("http://127.0.0.1:8080/?action=snapshot", p),
                         "http://192.168.0.40:8080/?action=snapshot")
        self.assertEqual(p3._join("/webcam/?action=snapshot", p), "http://192.168.0.40/webcam/?action=snapshot")
        self.assertEqual(p3._join("/webcam/?action=snapshot", {"url": "http://192.168.0.40:7125"}),
                         "http://192.168.0.40/webcam/?action=snapshot")

    def test_the_key_never_goes_to_a_camera_elsewhere(self):
        o = OctoPrint()
        cam = Fake({"/snap.jpg": (200, JPEG)})
        self.fakes = [o, cam]
        elsewhere = cam.url.replace("127.0.0.1", "localhost")
        FAKE.append(elsewhere)
        try:
            self.assertEqual(p3.snapshot(entry("ender", o.url, key="OCTOKEY", camera=elsewhere + "/snap.jpg"))[1], "jpg")
        finally:
            FAKE.remove(elsewhere)
        self.assertNotIn("X-Api-Key", cam.asked[-1][1])

    def test_no_camera(self):
        o = OctoPrint(snapshot="")
        self.fakes = [o]
        self.assertEqual(p3.snapshot(entry("ender", o.url, key="OCTOKEY")), (None, "it has no camera set up"))


def r(state, progress=50.0, file="benchy", message="", elapsed=3600):
    return p3._reading(state, file, progress, 600, elapsed, None, None, message)


class Changes(unittest.TestCase):
    def said(self, old, new):
        return p3.changes("voron", old, new)

    def test_the_things_it_says(self):
        self.assertEqual(self.said(r("printing"), r("done", 100)), [("done", "voron finished printing benchy, after 1 h 00 min.")])
        self.assertEqual(self.said(r("printing", 100), r("idle", 100))[0][0], "done")        # OctoPrint's way
        self.assertEqual(self.said(r("printing", 63), r("idle", 0)),
                         [("cancelled", "voron's print of benchy was stopped at 63%.")])
        self.assertEqual(self.said(r("printing"), r("failed", message="Heater extruder not heating")),
                         [("failed", "voron stopped printing benchy with an error at 50%: Heater extruder not heating.")])
        self.assertEqual(self.said(r("printing"), r("off")),
                         [("failed", "voron stopped printing benchy with an error at 50%: the printer stopped answering.")])
        self.assertEqual(self.said(r("printing"), r("paused", 71)), [("paused", "voron paused benchy at 71%.")])
        self.assertEqual(self.said(r("printing"), r("attention"))[0][0], "attention")

    def test_nothing_new_nothing_said(self):
        for old, new in ((None, r("printing")), (r("printing"), r("printing", 60)), (r("idle"), r("idle")),
                         (r("done"), r("idle")), (r("paused"), r("paused")), (r("idle"), r("printing")),
                         (r("paused"), r("printing")), (r("cancelled"), r("idle"))):
            self.assertEqual(self.said(old, new), [], (old and old["state"], new["state"]))


class Watching(unittest.TestCase):
    def setUp(self):
        self.m = Moonraker()
        self.told = []
        self.dir = tempfile.mkdtemp()
        self.patches = [mock.patch.object(p3, "_printers", [entry("voron", self.m.url)]),
                        mock.patch.object(p3.config, "AGENT_DIR", self.dir)]
        for p in self.patches:
            p.start()
        p3._state.clear(), p3._misses.clear(), p3._lost.clear(), p3._estimates.clear()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.m.close()
        p3._state.clear()

    def test_a_finish_is_said_with_its_picture(self):
        sent = []
        import ui
        from plugins import discord
        from voice import speech

        with mock.patch.object(ui, "add_message", lambda who, text: sent.append(("chat", text))), \
                mock.patch.object(discord, "tell_owners", lambda text, file=None: sent.append(("discord", text, file))), \
                mock.patch.object(speech, "speak", lambda text: sent.append(("spoken", text))):
            p3.look()
            self.assertEqual(sent, [])
            self.assertIn("3D printing: voron: printing benchy 0.2mm, 50%", p3.prompt_line())
            self.m.now = klipper("complete", 1.0, 7200)
            p3.look()
        picture = os.path.join(self.dir, "printer3d", "voron.jpg")
        self.assertEqual(sent, [
            ("chat", f"voron finished printing benchy 0.2mm, after 2 h 00 min. (picture: {picture})"),
            ("discord", "voron finished printing benchy 0.2mm, after 2 h 00 min.", (JPEG, "voron.jpg")),
            ("spoken", "voron finished printing benchy 0.2mm, after 2 h 00 min.")])
        with open(picture, "rb") as f:
            self.assertEqual(f.read(), JPEG)
        self.assertEqual(p3.prompt_line(), "")

    def test_lost_mid_print_and_back(self):
        told = []
        with mock.patch.object(p3, "_tell", lambda what, text, p=None: told.append((what, text))):
            p3.look()
            self.m.close()
            for _ in range(p3.LOST_AFTER + 2):
                p3.look()
            self.assertEqual([w for w, _ in told], ["lost"])
            self.assertIn("Lost touch with voron while it was printing benchy 0.2mm (50%)", told[0][1])
            again = Moonraker(state="cancelled", progress=0.5)
            p3._printers[0]["url"] = again.url
            try:
                p3.look()
            finally:
                again.close()
        self.assertEqual([w for w, _ in told], ["lost", "found", "cancelled"])

    def test_switched_off_while_idle_isnt_news(self):
        told = []
        self.m.now = klipper("standby", 0, 0)
        with mock.patch.object(p3, "_tell", lambda what, text, p=None: told.append(what)):
            p3.look()
            self.m.close()
            for _ in range(p3.LOST_AFTER + 1):
                p3.look()
            back = Moonraker(state="standby", progress=0)
            p3._printers[0]["url"] = back.url
            try:
                p3.look()
            finally:
                back.close()
        self.assertEqual(told, [])


class Tool(unittest.TestCase):
    def tearDown(self):
        for f in getattr(self, "fakes", []):
            f.close()

    def test_status_and_a_look(self):
        m, o = Moonraker(), OctoPrint()
        self.fakes = [m, o]
        printers = [entry("voron", m.url), entry("ender", o.url, key="OCTOKEY")]
        from senses import vision

        with mock.patch.object(p3, "_printers", printers), mock.patch.object(p3, "_tell", lambda *a, **k: None), \
                mock.patch.object(vision, "_model_is_blind", lambda: False), \
                mock.patch.object(vision, "stash") as stash:
            text = p3._status()
            self.assertIn("voron: printing benchy 0.2mm, 50%, about 1 h 00 min left (1 h 00 min in); "
                          "nozzle 215°C of 215, bed 60°C of 60.", text)
            self.assertIn("ender: printing ender cube, 40%, about 30 min left (20 min in); nozzle 200°C of 200", text)
            text = p3._status("ender", look=True)
            self.assertNotIn("voron", text)
            self.assertIn("A picture from ender's camera is attached", text)
            self.assertTrue(stash.call_args[0][0].startswith("data:image/jpeg;base64,"))
            self.assertIn("No printer called 'prusa'", p3._status("prusa"))

    def test_nothing_set_up(self):
        with mock.patch.object(p3, "_printers", []):
            self.assertIn("plugins.printer3d.printers", p3._status())

    def test_the_words_she_reads(self):
        import tools
        spec = tools._REGISTRY["printer3d_status"]["spec"]["function"]
        self.assertEqual(spec["description"],
                         "The user's 3D printers: what's printing, how far along, time left and temperatures. "
                         "look: true also shows you a picture from the printer's camera, for \"how's the print looking?\".")
        self.assertEqual(set(spec["parameters"]["properties"]), {"printer", "look"})

    def test_stream_chat_cant_reach_it(self):
        from core import chatroom
        self.assertNotIn("printer3d_status", chatroom.TOOL_CEILING)


class Settings(unittest.TestCase):
    def test_entries(self):
        with mock.patch.object(p3.config, "plugin_settings", lambda name: {"printers": {
                "voron": "192.168.0.40", "mk4": {"url": "http://192.168.0.41/", "key": "k", "kind": "prusalink"},
                "bad": {"url": ""}, "odd": {"url": "http://x", "kind": "bambu"}}, "every": 2}):
            s = p3.settings()
        self.assertEqual([p["name"] for p in s["printers"]], ["voron", "mk4"])
        self.assertEqual(s["printers"][0]["url"], "http://192.168.0.40")
        self.assertEqual((s["printers"][1]["url"], s["printers"][1]["kind"]), ("http://192.168.0.41", "prusalink"))
        self.assertEqual(s["every"], 10)


class Review(unittest.TestCase):
    """What going over it found."""

    def tearDown(self):
        for f in getattr(self, "fakes", []):
            f.close()

    def test_the_key_doesnt_follow_a_redirect_elsewhere(self):
        elsewhere = Fake({"/api/job": (200, octo_job())})
        here = Fake({"/api/job": (302, b"", )}, key="OCTOKEY")
        self.fakes = [elsewhere, here]
        away = elsewhere.url.replace("127.0.0.1", "localhost")
        FAKE.append(away)
        here.routes["/api/job"] = (302, b"")
        import http.server
        orig = http.server.BaseHTTPRequestHandler.send_response

        def moved(handler, code, message=None):
            orig(handler, code, message)
            if code == 302:
                handler.send_header("Location", away + "/api/job")
        try:
            with mock.patch.object(http.server.BaseHTTPRequestHandler, "send_response", moved):
                got = p3._get(entry("ender", here.url, key="OCTOKEY", kind="octoprint"), "/api/job")
        finally:
            FAKE.remove(away)
        self.assertEqual(got["state"], "Printing")
        self.assertEqual(here.asked[-1][1].get("X-Api-Key"), "OCTOKEY")
        self.assertNotIn("X-Api-Key", elsewhere.asked[-1][1])

    def test_copying_to_the_sd_card_isnt_a_print(self):
        o = OctoPrint()
        self.fakes = [o]
        p = entry("ender", o.url, key="OCTOKEY")
        o.job = octo_job("Transferring file to SD", 30.0)
        old = p3.read(p)
        self.assertEqual(old["state"], "busy")
        o.job = octo_job("Operational", 100.0)
        self.assertEqual(p3.changes("ender", old, p3.read(p)), [])

    def test_prusalink_busy_mid_print_then_finished(self):
        k = PrusaLink()
        self.fakes = [k]
        told = []
        with mock.patch.object(p3, "_printers", [entry("mk4", k.url)]), \
                mock.patch.object(p3, "_tell", lambda what, text, p=None: told.append(what)):
            p3._state.clear()
            p3.look()
            k.now = prusa_status("BUSY", 99.0)
            self.assertEqual(p3.look()["mk4"]["state"], "printing")
            k.now = prusa_status("FINISHED", 100.0)
            p3.look()
        p3._state.clear()
        self.assertEqual(told, ["done"])

    def test_klipper_restarting_mid_print_is_a_failure(self):
        m = Moonraker(hooks="startup")
        self.fakes = [m]
        new = p3.read(entry("voron", m.url))
        self.assertEqual(p3.changes("voron", r("printing"), new)[0],
                         ("failed", "voron stopped printing benchy 0.2mm with an error at 50%: Klipper is restarting."))

    def test_two_printers_with_one_name(self):
        ps = p3._unique([entry("mainsailos", "http://192.168.0.40:7125"), entry("mainsailos", "http://192.168.0.41:7125"),
                         entry("mk4", "http://192.168.0.42")])
        self.assertEqual([p["name"] for p in ps], ["mainsailos (192.168.0.40)", "mainsailos (192.168.0.41)", "mk4"])

    def test_the_last_minute(self):
        self.assertIn("benchy, 99%, under a minute left", p3.describe("voron", p3._reading("printing", "benchy", 99, 20)))

    def test_the_situation_line_has_no_temperatures(self):
        p3._state["voron"] = p3._reading("printing", "a_b; c.gcode", 10, 600, 60, (200, 200), (60, 60))
        try:
            self.assertEqual(p3.prompt_line(), "3D printing: voron: printing a b; c, 10%, about 10 min left (1 min in).\n")
        finally:
            p3._state.clear()

    def test_prusalink_with_no_camera(self):
        k = PrusaLink()
        del k.routes["/api/v1/cameras/snap"]
        self.fakes = [k]
        self.assertEqual(p3.snapshot(entry("mk4", k.url)), (None, "it has no camera set up"))

    def test_printers_switched_on_later_are_found(self):
        m = Moonraker()
        self.fakes = [m]
        first = entry("voron", m.url)
        later = entry("k1", "http://192.168.0.77:7125")
        with mock.patch.object(p3, "_printers", [first]), mock.patch.object(p3, "discover", lambda: [first, later]):
            p3._find_more()
            self.assertEqual([p["name"] for p in p3._printers], ["voron", "k1"])


if __name__ == "__main__":
    unittest.main()
