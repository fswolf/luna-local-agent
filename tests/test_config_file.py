"""config.json written out whole (core/config_file.py): every setting from
config.example.json filled in, yours never touched, changed defaults
applied once.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
from config.schema import SCHEMA  # noqa: E402
from core import config_file  # noqa: E402

# Left out of config.example.json on purpose (see core/config_file.py)
LEFT_OUT = {"name", "tools.disabled", "tts.elevenlabs.stability", "tts.elevenlabs.similarity_boost",
            "portrait.fan.gain",
            "tts.api_key"}          # and nightstand.*: portrait/nightstand.json (life/nightstand.py)


def leaves(node, prefix=""):
    for key, value in node.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict) and value and path not in config_file.WHOLE:
            yield from leaves(value, path)
        else:
            yield path


class TheExample(unittest.TestCase):
    def test_it_has_every_setting(self):
        with open(config_file.EXAMPLE, encoding="utf-8") as f:
            have = set(leaves(json.load(f)))
        self.assertEqual([k for k in SCHEMA if k not in have and k not in LEFT_OUT and not k.startswith("nightstand.")], [])
        self.assertEqual([k for k in LEFT_OUT if k in have], [])

    def test_each_changed_default_is_the_example_s_and_the_code_s(self):
        # a CHANGED entry moves installs to a new default: the example (new installs) and the
        # built-in fallback have to say the same, or the three would disagree
        import json as _json
        import re
        from core import config_file as cf
        with open(cf.EXAMPLE, encoding="utf-8") as f:
            example = _json.load(f)
        # where each one's built-in fallback is written: (file, the line that sets it)
        code = {"mood.warmth": ("config/moods.py", r'MOOD_WARMTH = number\(_mood_cfg, "warmth", ([\d.]+)\)'),
                "plugins.ask.max_tokens": ("plugins/ask.py", r"(?m)^MAX_TOKENS = (\d+)$")}
        for _id, path, _old, new, _force in cf.CHANGED:
            node = example
            for part in path.split("."):
                node = node[part]
            self.assertEqual(node, new, path)
            if path in code:
                name, pattern = code[path]
                with open(os.path.join(cf.ROOT, name), encoding="utf-8") as f:
                    found = re.search(pattern, f.read())
                self.assertIsNotNone(found, name)
                self.assertEqual(float(found.group(1)), new, path)

    def test_whole_blocks_are_the_schemas(self):
        self.assertEqual(config_file.WHOLE, {k for k, v in SCHEMA.items() if v[0] == "dict"})


class Filling(unittest.TestCase):
    EXAMPLE = {"voice": "af_bella", "mood": {"enabled": True, "warmth": 0.45, "forgive": 0.5},
               "generation": {"sampling": {"qwen": {"temperature": 1.0}}},
               "plugins": {"adventure": {"enabled": False}, "chess": {"enabled": False}}}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.patches = [mock.patch.object(config_file, "CONFIG", os.path.join(self.dir, "config.json")),
                        mock.patch.object(config_file, "CHANGED", []),         # its own, in the tests about them
                        mock.patch.object(config_file, "EXAMPLE", os.path.join(self.dir, "example.json")),
                        mock.patch.object(config_file, "STATE", os.path.join(self.dir, "agent", "state.json")),
                        mock.patch.object(config_file, "STAND", os.path.join(self.dir, "nightstand.json")),   # never yours
                        mock.patch.object(config_file, "STAND_EXAMPLE", os.path.join(self.dir, "nightstand.example.json"))]
        for p in self.patches:
            p.start()
        self.write(config_file.EXAMPLE, self.EXAMPLE)
        shutil.copy(os.path.join(config.BASE_DIR, "portrait", "nightstand.example.json"), config_file.STAND_EXAMPLE)
        with open(config_file.STAND_EXAMPLE, encoding="utf-8") as f:
            example = json.load(f)
        config_file.write_stand({**example, "_added": [k for k in example if not k.startswith("_")]})   # yours, up to date

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def mine(self):
        with open(config_file.CONFIG, encoding="utf-8") as f:
            return json.load(f)

    def test_a_first_start_gets_everything(self):
        notes = config_file.update()
        self.assertEqual(self.mine(), self.EXAMPLE)
        self.assertIn("every setting", notes[0])

    def test_yours_kept_the_rest_filled_in_order(self):
        self.write(config_file.CONFIG, {"mine": 1, "mood": {"warmth": 0.35, "extra": "x"}, "voice": "af_sky",
                                        "generation": {"sampling": {"gemma": {"temperature": 0.7}}}})
        notes = config_file.update()
        got = self.mine()
        self.assertEqual(got["mood"], {"enabled": True, "warmth": 0.35, "forgive": 0.5, "extra": "x"})
        self.assertEqual(list(got["mood"]), ["enabled", "warmth", "forgive", "extra"])
        self.assertEqual(got["voice"], "af_sky")
        self.assertEqual(got["generation"]["sampling"], {"gemma": {"temperature": 0.7}})   # a whole setting: yours as is
        self.assertEqual(list(got)[-1], "mine")
        self.assertIn("written in", notes[0])
        before = os.path.getmtime(config_file.CONFIG)
        self.assertEqual(config_file.update(), [])               # nothing more to do: not written again
        self.assertEqual(os.path.getmtime(config_file.CONFIG), before)

    def test_the_old_game_blocks_get_carried_over_first(self):
        self.write(config_file.CONFIG, {"plugins": {"zork": {"enabled": True}}})
        config_file.update()
        self.assertNotIn("adventure", self.mine()["plugins"])
        self.assertIn("chess", self.mine()["plugins"])

    def test_settings_that_do_nothing_any_more_are_taken_out(self):
        self.write(config_file.EXAMPLE, {"portrait": {"sticky_notes": True}})
        self.write(config_file.CONFIG, {"portrait": {"sticky_notes": False, "plushie": {"moods": ["sad"], "after": 5}}})
        notes = config_file.update()
        self.assertEqual(self.mine()["portrait"], {"sticky_notes": False})
        self.assertEqual(notes, ["config.json: 2 settings that no longer do anything taken out."])
        self.assertEqual(config_file.update(), [])

    def stand(self):
        with open(config_file.STAND, encoding="utf-8") as f:
            return json.load(f)

    def test_the_nightstand_goes_to_its_own_file_with_your_values(self):
        self.write(config_file.EXAMPLE, {"portrait": {"dozing": {"enabled": True}}})
        self.write(config_file.CONFIG, {"portrait": {"coffee": {"enabled": False, "from": 5, "to": 11, "minutes": 20},
                                                     "reading": {"enabled": True, "after": 10, "minutes": 60},
                                                     "plushie": {"enabled": False}, "dozing": {"enabled": False}}})
        with open(config_file.STAND, encoding="utf-8") as f:
            before = f.read().splitlines()
        notes = config_file.update()
        self.assertEqual(self.mine()["portrait"], {"dozing": {"enabled": False}})
        stand = self.stand()
        self.assertEqual((stand["cup"]["enabled"], stand["cup"]["minutes"], stand["cup"]["wake"]), (False, 20, 0.03))
        self.assertEqual((stand["mochi"]["enabled"], stand["book"]["enabled"]), (False, True))
        self.assertNotIn("from", stand["cup"])
        self.assertIn("config.json: 4 nightstand settings moved to portrait/nightstand.json, with your values.", notes)
        self.assertIn("config.json: 4 settings that no longer do anything taken out.", notes)
        with open(config_file.STAND, encoding="utf-8") as f:
            after = f.read().splitlines()
        self.assertEqual([a[:12] for a, b in zip(before, after) if a != b], ['  "mochi": {', '  "cup": {"e'])   # only theirs
        self.assertEqual(config_file.update(), [])                   # once

    def test_the_days_own_block_wins(self):
        self.write(config_file.EXAMPLE, {"portrait": {"sounds": True}})
        self.write(config_file.CONFIG, {"portrait": {"coffee": {"enabled": False, "minutes": 20},
                                                     "nightstand": {"cup": {"minutes": 55}, "binky": {"enabled": False},
                                                                    "lamp": {"enabled": True}, "blanket": 3}}})
        notes = config_file.update()
        stand = self.stand()
        self.assertEqual((stand["cup"]["enabled"], stand["cup"]["minutes"], stand["binky"]["enabled"]), (False, 55, False))
        self.assertNotIn("lamp", stand)                              # not on the file: nothing to set
        self.assertEqual(self.mine()["portrait"], {"sounds": True})
        self.assertIn("config.json: 3 nightstand settings moved to portrait/nightstand.json, with your values.", notes)
        self.assertIn("config.json: nightstand settings that couldn't move, taken out: portrait.nightstand.blanket "
                      "(not a {...} of settings), portrait.nightstand.lamp (the nightstand has no lamp).", notes)

    def test_values_are_read_the_way_the_nightstand_reads_them(self):
        self.write(config_file.EXAMPLE, {"portrait": {"sounds": True}})
        self.write(config_file.CONFIG, {"portrait": {"plushie": {"enabled": "false"}, "reading": {"enabled": 0},
                                                     "coffee": {"enabled": "maybe", "minutes": "25", "wake": "lots",
                                                                "sip_minutes": -1},
                                                     "nightstand": {"blanket": {"enabled": "off"}, "binky": {"enabled": 1}}}})
        notes = config_file.update()
        stand = self.stand()
        self.assertEqual([stand[k]["enabled"] for k in ("mochi", "book", "blanket", "binky", "cup")], [False, False, False, True, True])
        self.assertEqual((stand["cup"]["minutes"], stand["cup"]["wake"], stand["cup"]["sip_minutes"]), (25, 0.03, 4))
        self.assertIn("config.json: nightstand settings that couldn't move, taken out: portrait.coffee.enabled (\"maybe\" isn't "
                      "on or off), portrait.coffee.wake (\"lots\" isn't a number of 0 or more), portrait.coffee.sip_minutes "
                      "(-1 isn't a number of 0 or more).", notes)
        self.assertEqual(self.mine()["portrait"], {"sounds": True})

    def test_an_empty_block_leaves_too(self):
        self.write(config_file.EXAMPLE, {"portrait": {"sounds": True}})
        self.write(config_file.CONFIG, {"portrait": {"sounds": True, "nightstand": {}, "reading": {}}})
        self.assertEqual(config_file.update(), [])
        self.assertEqual(self.mine()["portrait"], {"sounds": True})

    def test_an_old_value_that_isnt_a_block_is_left_alone(self):
        self.write(config_file.EXAMPLE, {"portrait": {"sounds": True}})
        self.write(config_file.CONFIG, {"portrait": {"plushie": 3}})
        config_file.update()
        self.assertEqual(self.mine()["portrait"], {"plushie": 3, "sounds": True})

    def test_no_file_to_take_them_leaves_them(self):
        os.remove(config_file.STAND)
        os.remove(config_file.STAND_EXAMPLE)
        self.write(config_file.EXAMPLE, {"portrait": {"sounds": True}})
        self.write(config_file.CONFIG, {"portrait": {"plushie": {"enabled": False}}})
        notes = config_file.update()
        self.assertEqual(self.mine()["portrait"]["plushie"], {"enabled": False})
        self.assertTrue(any("couldn't go to portrait/nightstand.json" in n for n in notes), notes)

    def state(self):
        with open(config_file.STATE, encoding="utf-8") as f:
            return json.load(f)

    def test_yours_is_made_from_the_shipped_one(self):
        os.remove(config_file.STAND)
        notes = config_file.update()
        example = json.load(open(config_file.STAND_EXAMPLE, encoding="utf-8"))
        self.assertEqual(self.stand(), {**example, "_added": ["book", "mochi", "cup", "glowsticks", "blanket", "binky"]})
        self.assertIn("Made portrait/nightstand.json from portrait/nightstand.example.json: the nightstand, yours to change.", notes)
        self.assertNotIn("nightstand", self.state() if os.path.exists(config_file.STATE) else {})   # that one is in git

    def test_what_an_update_adds_is_added_once(self):
        config_file.update()                                          # yours as it is: everything on it counted as added
        self.assertEqual(self.stand()["_added"], ["book", "mochi", "cup", "glowsticks", "blanket", "binky"])
        stand = self.stand()
        del stand["binky"]                                            # you took the binky out
        stand["cup"]["minutes"] = 25
        config_file.write_stand(stand)
        example = json.load(open(config_file.STAND_EXAMPLE, encoding="utf-8"))
        example["fan"] = {"prop": "fan"}
        example["_about"] = "New words."
        config_file.write_stand(example, config_file.STAND_EXAMPLE)
        notes = config_file.update()
        stand = self.stand()
        self.assertIn("portrait/nightstand.json: new on the nightstand, added: fan.", notes)
        self.assertEqual((stand["fan"], stand["cup"]["minutes"], "binky" in stand, list(stand)[0], stand["_about"]),
                         ({"prop": "fan"}, 25, False, "_about", "New words."))
        del stand["fan"]
        config_file.write_stand(stand)
        self.assertEqual(config_file.update(), [])                    # taken out: stays out
        self.assertNotIn("fan", self.stand())
        with open(config_file.STAND, encoding="utf-8") as f:
            before = f.read()
        config_file.update()
        with open(config_file.STAND, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)                        # nothing new: not written again

    def test_one_from_before_the_list_counts_what_it_has(self):
        stand = self.stand()
        del stand["glowsticks"], stand["_added"]                      # an older one of yours: no glow sticks, no _added
        config_file.write_stand(stand)
        self.assertIn("portrait/nightstand.json: new on the nightstand, added: glowsticks.", config_file.update())
        self.assertIn("glowsticks", self.stand())

    def test_a_broken_one_of_yours_is_left_alone(self):
        with open(config_file.STAND, "w") as f:
            f.write("{oops")
        notes = config_file.update()
        self.assertTrue(any("couldn't be brought up to date" in n for n in notes), notes)
        with open(config_file.STAND) as f:
            self.assertEqual(f.read(), "{oops")

    def test_retired_ones_are_gone_everywhere(self):
        with open(os.path.join(config.BASE_DIR, "config.example.json"), encoding="utf-8") as f:
            example = json.load(f)
        for path in config_file.RETIRED:
            self.assertNotIn(path, SCHEMA)
            self.assertNotIn(path, config.SETTINGS)
            self.assertFalse(config_file._get(example, path)[1], path)

    def test_a_broken_file_is_left_alone(self):
        with open(config_file.CONFIG, "w") as f:
            f.write('{"voice": "af_sky",}')
        notes = config_file.update()
        with open(config_file.CONFIG) as f:
            self.assertEqual(f.read(), '{"voice": "af_sky",}')
        self.assertIn("can't be read", notes[0])

    def test_changed_defaults_once_and_only_where_unchanged(self):
        self.write(config_file.CONFIG, {"mood": {"warmth": 0.45, "forgive": 0.35}})
        changes = [("a", "mood.warmth", 0.45, 0.4, False), ("b", "mood.forgive", 0.5, 0.6, False)]
        with mock.patch.object(config_file, "CHANGED", changes):
            notes = config_file.update()
            self.assertEqual(self.mine()["mood"]["warmth"], 0.4)       # still the old default: moved
            self.assertEqual(self.mine()["mood"]["forgive"], 0.35)     # yours: kept
            self.assertTrue(any("mood.warmth" in n and "/set" in n for n in notes))
            self.write(config_file.CONFIG, dict(self.mine(), mood={"warmth": 0.45}))
            config_file.update()
            self.assertEqual(self.mine()["mood"]["warmth"], 0.45)      # once only
        with mock.patch.object(config_file, "CHANGED", changes + [("c", "mood.forgive", 0.5, 0.7, True)]):
            config_file.update()
            self.assertEqual(self.mine()["mood"]["forgive"], 0.7)      # force: whatever it was

    def test_a_fresh_install_starts_with_them_applied(self):
        with mock.patch.object(config_file, "CHANGED", [("a", "mood.warmth", 0.3, 0.45, True)]):
            config_file.update()
            self.assertEqual(self.mine()["mood"]["warmth"], 0.45)
            with open(config_file.STATE) as f:
                self.assertEqual(json.load(f)["applied"], ["a"])


class SettingsPage(unittest.TestCase):
    def test_set_means_different_from_the_default(self):
        from ui import settings_pane

        with mock.patch.object(config, "_stored", return_value=45):
            self.assertEqual(settings_pane._value("mood.settle_minutes"), (45, False))
        with mock.patch.object(config, "_stored", return_value=30):
            self.assertEqual(settings_pane._value("mood.settle_minutes"), (30, True))


if __name__ == "__main__":
    unittest.main()
