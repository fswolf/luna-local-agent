"""The 3D room (portrait.scene 3d, portrait/viewer/room.js): the setting, and
what the portrait page is told about portrait/room/."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402


class Setting(unittest.TestCase):
    def test_scene_is_2d_or_3d(self):
        self.assertEqual(config._coerce("portrait.scene", "3D"), "3d")
        self.assertEqual(config._coerce("portrait.scene", "2d"), "2d")
        with self.assertRaises(ValueError):
            config._coerce("portrait.scene", "4d")

    def test_listed_and_live(self):
        from config.schema import SCHEMA
        self.assertEqual(SCHEMA["portrait.scene"][2], ("2d", "3d"))
        self.assertTrue(config.applies_now("portrait.scene"))


class Room(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.p = mock.patch.object(config, "BASE_DIR", self.base); self.p.start()
        self.room = os.path.join(self.base, "portrait", "room")

    def tearDown(self):
        self.p.stop(); shutil.rmtree(self.base, ignore_errors=True)

    def touch(self, *parts):
        path = os.path.join(self.room, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "wb").close()

    def test_none_without_the_model(self):
        self.assertIsNone(config.room())

    def test_windows_and_pictures(self):
        self.touch("room.glb")
        self.touch("textures", "window", "winter_night.png")
        self.touch("textures", "window", "notes.txt")
        self.touch("img", "b.jpg"); self.touch("img", "a.png"); self.touch("img", ".hidden.png")
        info = config.room()
        self.assertEqual(info["windows"], ["winter_night.png"])
        self.assertEqual(info["pictures"], ["a.png", "b.jpg"])
        self.assertIsInstance(info["v"], int)
        self.assertEqual(info["decor"], [])

    def test_decorations(self):
        self.touch("room.glb")
        self.touch("seasonal", "halloween.glb"); self.touch("seasonal", "christmas.glb")
        self.touch("seasonal", "christmas.blend"); self.touch("seasonal", ".x.glb")
        self.assertEqual(config.room()["decor"], ["christmas.glb", "halloween.glb"])

    def test_the_page_is_told(self):
        from web.portrait_config import portrait_config
        cfg = portrait_config()
        self.assertIn(cfg["scene"], ("2d", "3d"))
        self.assertIn("room", cfg)


class Served(unittest.TestCase):
    def test_room_files_but_not_the_blend(self):
        from web.portrait_serve import portrait_file
        self.assertEqual(portrait_file("room/room.blend")[0], 404)
        self.assertEqual(portrait_file("room/../../config.json")[0], 404)


if __name__ == "__main__":
    unittest.main()
