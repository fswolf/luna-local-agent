"""web/themes.py and the pages: every colour is a theme token, every theme has them all."""
import json
import os
import re
import unittest
from unittest import mock

from tests.offline import FAKE  # noqa: F401  (first: no real servers)

from web import chat_web, themes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = ["web/" + f for f in ("chat.html", "connections.html", "dataset.html",
                               "live.html", "network.html", "projects.html", "settings.html")] + \
        ["memory-manager/manager.py", "thought-viewer/viewer.py", "web/help_web.py"]


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


class Themes(unittest.TestCase):
    def test_every_theme_has_every_token(self):
        for name, t in themes.THEMES.items():
            self.assertEqual(set(t) - {"label"}, set(themes.TOKENS), name)
            for k in themes.TOKENS:
                self.assertRegex(t[k], r"^#[0-9a-f]{6}$", f"{name}.{k}")

    def test_the_setting_lists_them_all(self):
        from config.schema import SCHEMA
        self.assertEqual(set(SCHEMA["ui.theme"][2]), set(themes.THEMES))

    def test_pages_use_only_tokens_and_carry_the_defaults(self):
        purple = themes.THEMES["purple"]
        for path in PAGES:
            text = read(path)
            used = set(re.findall(r"var\(--t-([a-z0-9]+)\)", text))
            self.assertTrue(used <= set(themes.TOKENS), f"{path}: {used - set(themes.TOKENS)}")
            line = next(l for l in text.split("\n") if l.startswith(":root{--t-bg:"))
            defaults = dict(re.findall(r"--t-([a-z0-9]+):(#[0-9a-f]+);", line))
            self.assertEqual(defaults, {k: purple[k] for k in themes.TOKENS}, path)

    def test_one_off_colours_are_exact_in_purple_and_mixed_elsewhere(self):
        head = read("web/head.js")
        for path in PAGES + ["web/head.js"]:
            text = read(path)
            used = set(re.findall(r"var\(--t-c-([0-9a-f]{6})\)", text))
            have = set(re.findall(r"--t-c-([0-9a-f]{6}):#\1;", text + head))
            self.assertEqual(used - have, set(), f"{path}: no default for these")
            self.assertEqual(used - set(themes.APPROX), set(), f"{path}: no mix for these")
        for six, mix in themes.APPROX.items():
            self.assertTrue(set(re.findall(r"var\(--t-([a-z0-9]+)\)", mix)) <= set(themes.TOKENS), six)

    def test_the_header_gets_the_themes(self):
        with mock.patch("config.UI_THEME", "light", create=True):
            _code, _kind, js = chat_web.handle("GET", "/head.js", b"")
        self.assertNotIn("__THEME", js)
        self.assertIn('let theme = "light";', js)

    def test_the_header_picker_saves_it(self):
        with mock.patch("config.save_any", return_value=("forest", True)) as save:
            code, _kind, out = chat_web.handle("POST", "/theme", json.dumps({"name": "Forest"}).encode())
        self.assertEqual(code, 200)
        save.assert_called_once_with("ui.theme", "forest")
        code, _kind, _out = chat_web.handle("POST", "/theme", b'{"name": "neon"}')
        self.assertEqual(code, 400)

    def test_an_unknown_setting_is_purple(self):
        with mock.patch("config.UI_THEME", "neon", create=True):
            self.assertEqual(themes.current(), "purple")


if __name__ == "__main__":
    unittest.main()
