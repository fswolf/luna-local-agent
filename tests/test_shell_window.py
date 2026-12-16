"""web/shell_window.py: inside the Luna desktop app (client/), Luna's windows
are the app's, asked for over its little local API, not a browser's."""
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from tests.offline import FAKE  # noqa: F401

from web import portrait_window

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(ROOT, "web", "shell_window.py")


class FakeApp(BaseHTTPRequestHandler):
    calls = []
    open_ids = set()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.headers.get("X-Luna-Shell") != "tok":
            return self.send(403, {})
        FakeApp.calls.append((self.path, body))
        if self.path == "/open":
            FakeApp.open_ids.add("1")
            return self.send(200, {"id": "1"})
        if self.path == "/wait":
            return self.send(200, {"open": body.get("id") in FakeApp.open_ids})
        if self.path == "/close":
            FakeApp.open_ids.discard(body.get("id"))
        return self.send(200, {"ok": True})

    def send(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class ShellWindow(unittest.TestCase):
    def test_in_the_app_its_window_not_a_browser(self):
        with mock.patch.dict(os.environ, {"LUNA_SHELL": "http://127.0.0.1:1"}):
            cmd = portrait_window.command("http://127.0.0.1:8792/chat/", 900, 980, profile="luna-chat")
        self.assertEqual(cmd[1:], [HELPER, "http://127.0.0.1:8792/chat/", "900", "980", "luna-chat"])
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LUNA_SHELL", None)
            cmd = portrait_window.command("http://127.0.0.1:8792/chat/", 900, 980, profile="luna-chat")
        self.assertTrue(cmd is None or HELPER not in cmd)

    def test_it_lives_as_long_as_the_window(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeApp)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        env = dict(os.environ, LUNA_SHELL=f"http://127.0.0.1:{server.server_address[1]}", LUNA_SHELL_TOKEN="tok")
        env.pop("HTTP_PROXY", None), env.pop("http_proxy", None)
        FakeApp.calls.clear()
        FakeApp.open_ids.clear()
        proc = subprocess.Popen([sys.executable, HELPER, "http://127.0.0.1:8792/settings/", "1000", "900", "luna-settings"],
                                env=env)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        for _ in range(50):
            if FakeApp.open_ids:
                break
            threading.Event().wait(0.1)
        self.assertEqual(FakeApp.calls[0], ("/open", {"url": "http://127.0.0.1:8792/settings/", "width": 1000,
                                                      "height": 900, "profile": "luna-settings"}))
        self.assertIsNone(proc.poll())                  # the window's open: so is it
        proc.terminate()                                # stopping it closes the window
        proc.wait(5)
        self.assertIn(("/close", {"id": "1"}), FakeApp.calls)

    def test_quitting_tells_the_app(self):
        from web import shell_window

        with mock.patch.dict(os.environ, {"LUNA_SHELL": "http://127.0.0.1:1", "LUNA_SHELL_TOKEN": "tok"}), \
                mock.patch.object(shell_window, "_call") as call:
            shell_window.tell_quitting()
        call.assert_called_once_with("/quit", timeout=1)
        with mock.patch.dict(os.environ, {}), mock.patch.object(shell_window, "_call") as call:
            os.environ.pop("LUNA_SHELL", None)
            shell_window.tell_quitting()                 # not in the app: nothing asked
        call.assert_not_called()
        with mock.patch.dict(os.environ, {"LUNA_SHELL": "http://127.0.0.1:1"}), \
                mock.patch.object(shell_window, "_call", side_effect=OSError("gone")):
            shell_window.tell_quitting()                 # the app's gone already: quietly nothing

    def test_without_the_app_it_says_how_to_use_it(self):
        env = dict(os.environ)
        env.pop("LUNA_SHELL", None)
        out = subprocess.run([sys.executable, HELPER], env=env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 2)


if __name__ == "__main__":
    unittest.main()
