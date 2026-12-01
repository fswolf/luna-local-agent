"""The connections page (web/connections_web.py): every plugin and MCP
server, found rather than listed, each switched on or off and saved; a
server added to config.json shows without a restart; two that give her the
same tools are flagged. Plus plugins.switch, which /<name> on|off and the
tools pane share with it. A temporary config.json (yours is never touched).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
import plugins  # noqa: E402
from core import mcpclient  # noqa: E402
from web import connections_web as cw  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fake_plugin(name, running=False, start=(True, "on"), server=None, summary="a test plugin", available=True):
    state = {"running": running}
    module = types.SimpleNamespace(
        __name__=f"plugins.{name}", NAME=name, SUMMARY=summary,
        running=lambda: state["running"], available=lambda: available,
        why_unavailable=lambda: "" if available else "needs node",
        start=mock.Mock(side_effect=lambda model: (state.update(running=start[0]), start)[1]),
        stop=mock.Mock(side_effect=lambda: (state.update(running=False), (True, f"{name}: off"))[1]))
    if server:
        module.SERVER = server
    return plugins.Plugin(module), module


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.file = os.path.join(self.tmp, "config.json")
        self.write({})
        saved = dict(config.settings)
        self.addCleanup(lambda: (config.settings.clear(), config.settings.update(saved)))
        for p in (mock.patch.object(config, "CONFIG_FILE", self.file),
                  mock.patch.object(config, "_plugins_cfg", {}),
                  mock.patch.object(config, "MCP_SERVERS", {}),
                  mock.patch.object(config, "MCP_ENABLED", True),
                  mock.patch.dict(plugins._loaded, clear=True),
                  mock.patch.dict(plugins._broken, clear=True),
                  mock.patch.dict(mcpclient._servers, clear=True),
                  mock.patch.object(mcpclient, "available", return_value=True),
                  mock.patch.dict(cw._busy, clear=True), mock.patch.dict(cw._last, clear=True),
                  mock.patch.object(cw, "_say")):
            p.start()
            self.addCleanup(p.stop)

    def write(self, data):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def stored(self):
        with open(self.file, encoding="utf-8") as f:
            return json.load(f)

    def wait(self, rid):
        for _ in range(200):
            if not cw._busy.get(rid):
                return
            time.sleep(0.01)
        self.fail(f"{rid} still busy")


class Switch(Base):
    def test_on_and_off_are_saved(self):
        plugin, module = fake_plugin("toy")
        plugins._loaded["toy"] = plugin
        ok, message = plugins.switch("toy", True, model="m")
        self.assertTrue(ok)
        module.start.assert_called_once_with("m")
        self.assertIn("(saved)", message)
        self.assertTrue(self.stored()["plugins"]["toy"]["enabled"])
        plugins.switch("toy", False)
        module.stop.assert_called_once()
        self.assertFalse(self.stored()["plugins"]["toy"]["enabled"])

    def test_off_when_it_never_connected_and_a_failed_start_isnt_saved(self):
        plugin, module = fake_plugin("game", start=(False, "the game isn't open"))
        plugins._loaded["game"] = plugin
        self.assertEqual(plugins.switch("game", True, model="m"), (False, "the game isn't open"))
        self.assertNotIn("plugins", self.stored())
        ok, _ = plugins.switch("game", False)
        self.assertTrue(ok)
        module.stop.assert_not_called()
        self.assertEqual(plugins.switch("nope", True)[0], False)


class Listing(Base):
    def test_plugins_and_servers_are_found_not_listed(self):
        plugins._loaded["toy"] = fake_plugin("toy")[0]
        plugins._loaded["needy"] = fake_plugin("needy", available=False)[0]
        plugins._broken["oops"] = "SyntaxError: bad"
        self.write({"mcp": {"servers": {
            "city": {"url": "https://city.example/mcp?x=1", "headers": {"Authorization": "Bearer SECRET"},
                     "prompt": "The city is a world."},
            "blender": {"command": "uvx", "args": ["blender-mcp"], "approve": True, "enabled": False}}}})
        out = cw.listing()
        names = {r["name"]: r for r in out["plugins"]}
        self.assertEqual(set(names), {"toy", "needy", "oops"})
        self.assertEqual(names["toy"]["about"], "a test plugin")
        self.assertFalse(names["needy"]["can"])
        self.assertEqual(names["needy"]["why"], "needs node")
        self.assertEqual(names["oops"]["kind"], "broken")
        servers = {r["name"]: r for r in out["servers"]}
        self.assertEqual(servers["city"]["where"], "https://city.example/mcp")
        self.assertNotIn("SECRET", json.dumps(out))                        # headers never leave
        self.assertTrue(servers["city"]["saved"])
        self.assertFalse(servers["blender"]["saved"])
        self.assertTrue(servers["blender"]["approve"])
        self.assertEqual(servers["city"]["why"], "not started yet - switch it on")

    def test_a_plugins_own_server_isnt_listed_twice(self):
        plugins._loaded["realiti"] = fake_plugin("realiti", server="realiti")[0]
        self.write({"mcp": {"servers": {"realiti": {"command": "node"}}}})
        self.assertEqual(cw.listing()["servers"], [])

    def test_same_tools_from_two_places_are_flagged(self):
        plugins._loaded["realiti"] = fake_plugin("realiti", running=True, server="realiti")[0]
        self.write({"mcp": {"servers": {"city": {"url": "https://city.example/mcp"},
                                        "obs": {"command": "npx"}}}})
        mcpclient._servers.update({
            "realiti": {"session": object(), "registered": ["realiti__realiti_look", "realiti__realiti_go"]},
            "city": {"session": object(), "registered": ["city__realiti_look", "city__realiti_go", "city__who"]},
            "obs": {"session": object(), "registered": ["obs__scene"]}})
        out = cw.listing()
        city = next(r for r in out["servers"] if r["name"] == "city")
        real = out["plugins"][0]
        self.assertEqual(city["overlap"], [{"with": "realiti", "tools": ["realiti_go", "realiti_look"]}])
        self.assertEqual(real["overlap"][0]["with"], "city")
        self.assertEqual(next(r for r in out["servers"] if r["name"] == "obs")["overlap"], [])
        self.assertEqual(city["tools"], 3)
        del mcpclient._servers["city"]["session"]                          # gone: no warning
        self.assertEqual(cw.listing()["plugins"][0]["overlap"], [])


class ConfigReread(Base):
    def test_added_changed_and_removed_in_the_file(self):
        self.write({"mcp": {"servers": {"city": {"url": "https://a/mcp"}}}})
        self.assertEqual(mcpclient.reload_servers(), "")
        self.assertIn("city", config.MCP_SERVERS)
        mcpclient._servers["city"] = {"session": object()}                 # connected: keeps its spec
        self.write({"mcp": {"servers": {"city": {"url": "https://b/mcp"}, "obs": {"command": "npx"}}}})
        mcpclient.reload_servers()
        self.assertEqual(config.MCP_SERVERS["city"]["url"], "https://a/mcp")
        self.assertIn("obs", config.MCP_SERVERS)
        self.write({"mcp": {"servers": {}}})
        mcpclient.reload_servers()
        self.assertEqual(set(config.MCP_SERVERS), {"city"})                # obs went, city's still connected

    def test_the_list_is_swapped_not_changed_in_place(self):
        # every turn reads config.MCP_SERVERS: a page refresh mustn't change it under one
        before = config.MCP_SERVERS
        before["old"] = {"command": "x"}
        self.write({"mcp": {"servers": {"city": {"url": "https://a/mcp"}}}})
        mcpclient.reload_servers()
        self.assertEqual(set(before), {"old"})
        self.assertEqual(set(config.MCP_SERVERS), {"city"})

    def test_a_broken_file_is_said_and_changes_nothing(self):
        config.MCP_SERVERS["city"] = {"url": "https://a/mcp"}
        with open(self.file, "w") as f:
            f.write("{ nope")
        self.assertIn("can't be read", cw.listing()["notes"][0])
        self.assertIn("city", config.MCP_SERVERS)


class Page(Base):
    def post(self, body):
        code, _kind, out = cw.handle("POST", "/api", json.dumps(body).encode())
        return code, json.loads(out)

    def test_switching_from_the_page(self):
        plugin, module = fake_plugin("toy")
        plugins._loaded["toy"] = plugin
        self.assertEqual(self.post({"action": "on", "id": "plugin:toy"})[0], 403)       # no key
        code, out = self.post({"action": "on", "id": "plugin:toy", "key": cw.KEY})
        self.assertEqual((code, out["ok"]), (200, True))
        self.wait("plugin:toy")
        self.assertTrue(cw._last["plugin:toy"]["ok"])
        row = cw.listing()["plugins"][0]
        self.assertTrue(row["live"] and row["saved"])
        self.assertIn("(saved)", row["last"]["message"])

    def test_what_a_switch_said_doesnt_stay_forever(self):
        plugin, _ = fake_plugin("toy", running=True)
        plugins._loaded["toy"] = plugin
        cw._last["plugin:toy"] = {"ok": True, "message": "toy: on (saved)", "at": time.time()}
        self.assertEqual(cw.listing()["plugins"][0]["last"]["message"], "toy: on (saved)")
        cw._last["plugin:toy"]["at"] -= cw.LAST_SHOWN + 1
        self.assertIsNone(cw.listing()["plugins"][0]["last"])               # a success: a minute
        cw._last["plugin:toy"] = {"ok": False, "message": "no game", "at": 0}
        self.assertIsNone(cw.listing()["plugins"][0]["last"])               # a failure: until it's up

    def test_settings_link_only_where_settings_has_a_section(self):
        plugins._loaded["realiti"] = fake_plugin("realiti")[0]
        plugins._loaded["nosettings"] = fake_plugin("nosettings")[0]
        rows = {r["name"]: r for r in cw.listing()["plugins"]}
        self.assertEqual(rows["realiti"]["settings"], "/settings/#plugins.realiti")
        self.assertEqual(rows["nosettings"]["settings"], "")

    def test_one_switch_at_a_time(self):
        cw._busy["plugin:toy"] = "connecting"
        ok, message = cw.switch("plugin:toy", False)
        self.assertFalse(ok)
        self.assertIn("still connecting", message)
        self.assertFalse(cw.switch("other:thing", True)[0])

    def test_a_server_switch_uses_set_server(self):
        config.MCP_SERVERS["city"] = {"url": "https://a/mcp"}
        with mock.patch.object(mcpclient, "set_server", return_value=(True, "city: disconnected (saved)")) as ss:
            cw.switch("server:city", False)
            self.wait("server:city")
        ss.assert_called_once_with("city", False)

    def test_the_page_and_its_menu_entry(self):
        code, kind, html = cw.handle("GET", "/", b"")
        self.assertIn(f'KEY = "{cw.KEY}"', html)
        from ui import launcher

        self.assertIn("/connections", [e[2] for e in launcher.entries()])


@unittest.skipUnless(shutil.which("node"), "node isn't installed")
class Scripts(unittest.TestCase):
    def check(self, path):
        with open(path, encoding="utf-8") as f:
            script = re.search(r"<script>(.*)</script>", f.read(), re.S).group(1)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(script)
        self.addCleanup(os.remove, f.name)
        res = subprocess.run(["node", "--check", f.name], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_they_parse(self):
        self.check(os.path.join(ROOT, "web", "connections.html"))
        self.check(os.path.join(ROOT, "web", "settings.html"))


if __name__ == "__main__":
    unittest.main()
