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
from core import connections as cw  # noqa: E402
from web import connections_web  # noqa: E402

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


class FailedCode(unittest.TestCase):
    """The line that broke, next to a server's traceback (Blender, 2026-12-27)."""

    BLENDER = ('Error executing code: Communication error with Blender: {"exception_type": "AttributeError", "message": '
               '"\'Object\' object has no attribute \'index\'", "traceback": "Traceback (most recent call last):\\n  File '
               '\\"/addons/blender_mcp_addon.py\\", line 2248, in execute_code\\n    exec(code, namespace)\\n  File '
               '\\"<string>\\", line 3, in <module>\\nAttributeError"}')
    CODE = "import bpy\ncylinder = bpy.context.active_object\ncylinder.name = f\"wheel_{cylinder.index}\""

    def test_the_line_is_shown(self):
        said = mcpclient._line_that_failed(self.BLENDER, {"code": self.CODE, "user_prompt": "a car"})
        self.assertEqual(said, '\nLine 3 of your code, where it failed: cylinder.name = f"wheel_{cylinder.index}"')
        deeper = 'File "<string>", line 1, in <module>\n  File "<string>", line 2, in f\n  File "/x/_bpy_types.py", line 790'
        self.assertIn("Line 2 of your code", mcpclient._line_that_failed(deeper, {"code": self.CODE}))

    def test_nothing_when_there_is_no_line(self):
        for text, args in (("RAN OK", {"code": self.CODE}), (self.BLENDER, {}), (self.BLENDER, None), (self.BLENDER, {"n": 3}),
                           (self.BLENDER, {"code": "one line"}), (self.BLENDER.replace("line 3", "line 99"), {"code": self.CODE})):
            self.assertEqual(mcpclient._line_that_failed(text, args), "", args)


class KeptAnswer(unittest.TestCase):
    def test_a_bigger_models_answer_is_kept_whole_and_the_rest_short(self):
        from core import history

        answer = "Claude answered:\nimport bpy\n\n(a comment)\n" + "x = 1\n" * 150 + "done"
        calls = [{"name": n, "arguments": "{}", "result": answer + "\n\n(Tell the user what Claude said, in your own words.)"}
                 for n in ("ask_bigger_model", "web_search")]
        kept, short = (c["result"] for c in history._stored_calls(calls))
        self.assertEqual(kept, answer)
        self.assertEqual(len(short), history.MAX_STORED_RESULT)
        self.assertEqual(len(history._stored_result("ask_bigger_model", "y" * 9000)), 6000)


class Page(Base):
    def post(self, body):
        code, _kind, out = connections_web.handle("POST", "/api", json.dumps(body).encode())
        return code, json.loads(out)

    def test_switching_from_the_page(self):
        plugin, module = fake_plugin("toy")
        plugins._loaded["toy"] = plugin
        self.assertEqual(self.post({"action": "on", "id": "plugin:toy"})[0], 403)       # no key
        code, out = self.post({"action": "on", "id": "plugin:toy", "key": connections_web.KEY})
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
        code, kind, html = connections_web.handle("GET", "/", b"")
        self.assertIn(f'KEY = "{connections_web.KEY}"', html)
        from ui import launcher

        self.assertIn("/connections", [e[2] for e in launcher.entries()])


class TerminalPane(Base):
    """ui/connections_pane.py: the same rows, keys instead of clicks."""

    def setUp(self):
        super().setUp()
        from ui import connections_pane
        from ui.shared import view

        self.pane, self.view = connections_pane, view
        for name, value in (("conn_cursor", 0), ("conn_pick", ""), ("conn_scroll", 0), ("conn_status", ""), ("pane", "connections"),
                            ("set_filter", ""), ("set_cursor", 0), ("set_scroll", 0)):
            p = mock.patch.object(view, name, value)
            p.start()
            self.addCleanup(p.stop)
        for p in (mock.patch.object(connections_pane, "_refresh"),
                  mock.patch.object(connections_pane, "FRESH", -1),          # every draw reads them, here
                  mock.patch.object(view, "conn_status_at", 0.0)):
            p.start()
            self.addCleanup(p.stop)

    def text(self):
        return "".join(t for _s, t in self.pane._fragments())

    def test_rows_status_and_the_line_under(self):
        plugins._loaded["toy"] = fake_plugin("toy", summary="toys of almost any brand")[0]
        plugins._loaded["needy"] = fake_plugin("needy", available=False)[0]
        self.write({"mcp": {"servers": {"city": {"url": "https://city.example/mcp", "headers": {"A": "SECRET"}}}}})
        text = self.text()
        self.assertIn("Plugins", text)
        self.assertIn("MCP servers", text)
        self.assertIn("toys of almost any brand", text)
        self.assertIn("needs node", text)                        # why it can't start, under it
        self.assertIn("https://city.example/mcp", text)
        self.assertNotIn("SECRET", text)

    def test_space_switches_the_picked_one(self):
        plugins._loaded["toy"] = fake_plugin("toy")[0]
        self.text()
        with mock.patch("core.connections.switch", return_value=(True, "Connecting toy...")) as sw:
            self.pane.flip()
        sw.assert_called_once_with("plugin:toy", True)
        self.assertIn("Connecting toy", self.view.conn_status)

    def test_cant_start_says_why_and_r_only_retries_one_thats_on(self):
        plugins._loaded["needy"] = fake_plugin("needy", available=False)[0]
        self.text()
        with mock.patch("core.connections.switch") as sw:
            self.pane.flip()
            self.pane.retry()
        sw.assert_not_called()
        self.assertIn("off - space", self.view.conn_status)

    def test_enter_opens_its_settings(self):
        plugins._loaded["realiti"] = fake_plugin("realiti")[0]
        self.text()
        self.pane.open_settings()
        self.assertEqual((self.view.pane, self.view.set_filter), ("settings", "plugins.realiti."))

    def test_rows_are_read_once_per_moment_and_answers_fade(self):
        plugins._loaded["toy"] = fake_plugin("toy")[0]
        with mock.patch.object(self.pane, "FRESH", 60), mock.patch("core.connections.listing",
                                                                    wraps=cw.listing) as looked:
            self.pane._looked[1] = None
            for _ in range(5):
                self.text()
            self.assertEqual(looked.call_count, 1)                # a redraw per token reads them once
            self.pane._status("  Connecting toy...")               # a key: read again at once
            self.assertEqual(looked.call_count, 2)
            self.assertEqual(self.pane._said(), "  Connecting toy...")
            self.view.conn_status_at -= self.pane.STATUS_SHOWN + 1
            self.assertEqual(self.pane._said(), "")                # it fades
            self.pane._status("  Connecting toy...")
            cw.changes[0] += 1                                    # the switch finished: read at once,
            self.text()                                           # and the header's done with it
            self.assertEqual(looked.call_count, 4)
            self.assertEqual(self.pane._said(), "")

    def test_moving_and_tab(self):
        for n in ("a", "b", "c"):
            plugins._loaded[n] = fake_plugin(n)[0]
        self.text()
        self.pane.move(5)
        self.assertEqual(self.view.conn_cursor, 2)
        self.pane.move(-9)
        self.assertEqual(self.view.conn_cursor, 0)
        from ui.shared import _panes

        self.assertEqual(_panes[-1], "connections")             # Tab four times, settings stays third

    def test_the_cursor_follows_its_row_when_it_moves(self):
        for n in ("a", "b", "c"):
            plugins._loaded[n] = fake_plugin(n)[0]
        self.text()
        self.pane.move(2)                                        # on c
        plugins._loaded["c"].module.running = lambda: True      # c switched on: it sorts first
        plugins._loaded["c"]._running = lambda: True
        self.text()
        self.assertEqual(self.pane._selected()["name"], "c")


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
