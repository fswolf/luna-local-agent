"""plugins.ask.models on the settings page: a box per provider, not 'edited in config.json'."""
import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401
from web import settings_web as sw


class AskModels(unittest.TestCase):
    def test_entry_is_a_box_per_provider(self):
        with mock.patch.object(sw.config, "plugin_settings", create=True):
            e = sw.entry(sw.ASK_MODELS)
        self.assertEqual(e["kind"], "models")
        keys = [c[0] for c in e["choices"]]
        self.assertIn("claude", keys)
        self.assertIn("deepseek", keys)
        self.assertTrue(all(c[2] for c in e["choices"]))          # the shipped model is the placeholder
        self.assertEqual(set(e["value"]), set(keys))

    def test_clean_drops_blanks_and_checks_names(self):
        self.assertEqual(sw._ask_models_clean({"claude": " claude-opus-5-5 ", "grok": ""}),
                         {"claude": "claude-opus-5-5"})
        with self.assertRaises(ValueError):
            sw._ask_models_clean({"claude": "rm -rf /"})
        with self.assertRaises(ValueError):
            sw._ask_models_clean({"nobody": "x"})
        with self.assertRaises(ValueError):
            sw._ask_models_clean("claude-opus-5-5")

    def test_change_saves_the_block_itself(self):
        with mock.patch.object(sw.config, "save_any", return_value=({}, True)) as save, \
             mock.patch.object(sw, "entry", return_value={}), \
             mock.patch.object(sw, "_pane") as pane:
            pane.return_value._all_paths.return_value = {sw.ASK_MODELS}
            ok, msg, _ = sw.change(sw.ASK_MODELS, {"claude": "claude-opus-5-5", "openai": ""})
        self.assertTrue(ok, msg)
        save.assert_called_once_with(sw.ASK_MODELS, {"claude": "claude-opus-5-5"})


if __name__ == "__main__":
    unittest.main()
