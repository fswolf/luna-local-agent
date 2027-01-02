"""The config folder move (core/config_file.py): ~/.config/ai-voice -> ~/.config/luna."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import config_file  # noqa: E402


class Move(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="config-move-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.user = os.path.join(self.tmp, "luna")
        self.legacy = os.path.join(self.tmp, "ai-voice")
        p1 = mock.patch.object(config_file, "USER_DIR", self.user)
        p2 = mock.patch.object(config_file, "LEGACY_DIR", self.legacy)
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)

    def make(self, path, mode):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("x")
        os.chmod(path, mode)
        return path

    def test_move_when_only_the_old_exists(self):
        self.make(os.path.join(self.legacy, "tts.json"), 0o600)
        notes = config_file._migrate_user_dir()
        self.assertTrue(os.path.exists(os.path.join(self.user, "tts.json")))
        self.assertFalse(os.path.exists(self.legacy))
        self.assertEqual(os.stat(os.path.join(self.user, "tts.json")).st_mode & 0o777, 0o600)
        self.assertEqual(len(notes), 1)
        self.assertIn("Moved", notes[0])

    def test_both_copy_only_what_is_missing_and_never_overwrite(self):
        os.makedirs(self.user, exist_ok=True)
        with open(os.path.join(self.user, "tts.json"), "w", encoding="utf-8") as f:
            f.write("NEW")
        self.make(os.path.join(self.legacy, "tts.json"), 0o600)   # exists in user: never overwritten
        self.make(os.path.join(self.legacy, "email.json"), 0o600)  # missing: copied
        notes = config_file._migrate_user_dir()
        self.assertEqual(open(os.path.join(self.user, "tts.json"), encoding="utf-8").read(), "NEW")
        self.assertTrue(os.path.exists(os.path.join(self.user, "email.json")))
        self.assertEqual(os.stat(os.path.join(self.user, "email.json")).st_mode & 0o777, 0o600)
        self.assertEqual(len(notes), 1)
        self.assertIn("Copied 1 file", notes[0])

    def test_neither_does_nothing(self):
        self.assertEqual(config_file._migrate_user_dir(), [])

    def test_migrate_user_dir_appends_to_notes(self):
        self.make(os.path.join(self.legacy, "tts.json"), 0o600)
        config_file.NOTES.clear()
        config_file.migrate_user_dir()
        self.assertTrue(any("Moved" in n for n in config_file.NOTES))


if __name__ == "__main__":
    unittest.main()
