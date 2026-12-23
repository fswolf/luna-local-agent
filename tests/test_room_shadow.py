"""Her shadow on the 3D room's floor (portrait.room_shadow, portrait.room_shadow_darkness,
portrait/viewer/room.js): settings that reach an open portrait straight away."""
import os
import re
import unittest
from unittest import mock

from tests.offline import FAKE  # noqa: F401  (first: no real servers)

import config

VIEWER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "portrait", "viewer")


class RoomShadowTest(unittest.TestCase):
    def test_settings_exist_and_apply_live(self):
        from config.schema import SCHEMA
        for path in ("portrait.room_shadow", "portrait.room_shadow_darkness"):
            self.assertIn(path, SCHEMA)
            self.assertTrue(config.SETTINGS[path][1], path)

    def test_on_by_default(self):
        self.assertTrue(config.PORTRAIT_ROOM_SHADOW)
        self.assertEqual(config.PORTRAIT_ROOM_SHADOW_DARKNESS, 0.35)

    def test_darkness_kept_between_0_and_1(self):
        coerce = config._coerce
        self.assertEqual(coerce("portrait.room_shadow_darkness", "0.5"), 0.5)
        self.assertEqual(coerce("portrait.room_shadow_darkness", "3"), 1.0)
        self.assertEqual(coerce("portrait.room_shadow_darkness", "-1"), 0.0)
        with self.assertRaises(ValueError):
            coerce("portrait.room_shadow_darkness", "dark")

    def test_the_page_gets_both(self):
        from web import livefeed
        with mock.patch.object(config, "PORTRAIT_ROOM_SHADOW", False), \
                mock.patch.object(config, "PORTRAIT_ROOM_SHADOW_DARKNESS", 0.6):
            self.assertEqual(livefeed.portrait_config()["room_shadow"], {"on": False, "darkness": 0.6})

    def test_changing_either_tells_the_portrait_both(self):
        from ui import settings_pane
        from web import livefeed
        sent = []
        with mock.patch.object(livefeed, "emit", lambda kind, **d: sent.append((kind, d))), \
                mock.patch.object(config, "PORTRAIT_ROOM_SHADOW", True), \
                mock.patch.object(config, "PORTRAIT_ROOM_SHADOW_DARKNESS", 0.2):
            settings_pane._after("portrait.room_shadow_darkness", 0.2)
            settings_pane._after("portrait.room_shadow", True)
        self.assertEqual(sent, [("room_shadow", {"on": True, "darkness": 0.2})] * 2)

    def test_the_portrait_acts_on_it(self):
        with open(os.path.join(VIEWER, "portrait.js"), encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(re.search(r"case 'room_shadow':[^\n]*\n\s*room\?\.shadow\(", text))
        with open(os.path.join(VIEWER, "room.js"), encoding="utf-8") as f:
            room = f.read()
        self.assertIn("shadow: setShadow", room)

    def test_cards_carry_it(self):
        from web import cards
        self.assertIn("portrait.room_shadow", cards.LOOK)
        self.assertIn("portrait.room_shadow_darkness", cards.LOOK)


if __name__ == "__main__":
    unittest.main()
