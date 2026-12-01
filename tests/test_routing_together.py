"""tools/routing.py TOGETHER: Files goes wherever Shell goes (2026-12-01: on half her website
turns she had run_command and no read_file or edit_file, and edited with sed)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
from core import turnctx  # noqa: E402
from tools import routing  # noqa: E402

GROUPS = {"get_time": "Time", "run_command": "Shell", "read_file": "Files", "edit_file": "Files",
          "a1": "Games", "c1": "Email", "d1": "Web", "e1": "Network"}
POOL = {n: {"spec": {"function": {"name": n, "description": f"{g} tool."}}} for n, g in GROUPS.items()}


def sent(core, scores):
    with mock.patch.object(config, "TOOLS_CORE", core), \
            mock.patch.object(config, "TOOLS_ROUTE_GROUPS", 1), \
            mock.patch.object(config, "TOOLS_STICKY_TURNS", 0), \
            mock.patch.object(routing, "_meaning", return_value=scores):
        with turnctx.begin():
            routing.begin_turn(track=False)
            return routing.choose("fix the banner on my site", POOL, GROUPS.get, quiet=True)


class FilesWithShell(unittest.TestCase):
    def test_shell_brings_files(self):
        names = sent(["Time", "Shell"], {"Web": 0.9, "Files": 0.1, "Games": 0.0})
        self.assertIn("run_command", names)
        self.assertTrue({"read_file", "edit_file"} <= names)

    def test_no_shell_no_pull(self):
        names = sent(["Time"], {"Web": 0.9, "Files": 0.1, "Games": 0.0, "Shell": 0.0})
        self.assertNotIn("read_file", names)


if __name__ == "__main__":
    unittest.main()
