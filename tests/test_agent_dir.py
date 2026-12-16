"""Her folder (config.AGENT_DIR): agent/ beside the code, or wherever
LUNA_AGENT_DIR says (the desktop app keeps it in Documents/Luna). Every file
of hers follows it, including the modules that don't import config.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROBE = """
import json, config
from mind import factstore, knowledge
from plugins import _zgame
from core import config_file
print(json.dumps([config.AGENT_DIR, config.AGENT_FILE, config.KNOWLEDGE_DEFAULT, factstore.DB_FILE,
                  knowledge.resolve("agent/knowledge"), _zgame.AGENT, config_file.STATE]))
"""


def probe(env):
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    return json.loads(out.stdout.strip().splitlines()[-1])


class AgentDir(unittest.TestCase):
    def test_beside_the_code_by_default(self):
        env = dict(os.environ)
        env.pop("LUNA_AGENT_DIR", None)
        self.assertEqual(probe(env)[0], os.path.join(ROOT, "agent"))

    def test_everything_follows_LUNA_AGENT_DIR(self):
        with tempfile.TemporaryDirectory() as tmp:
            luna = os.path.join(tmp, "Luna")
            got = probe(dict(os.environ, LUNA_AGENT_DIR=luna))
            self.assertEqual(got, [luna, os.path.join(luna, "agent.json"), os.path.join(luna, "knowledge"),
                                   os.path.join(luna, "facts.db"), os.path.realpath(os.path.join(luna, "knowledge")),
                                   luna, os.path.join(luna, "config_updates.json")])


if __name__ == "__main__":
    unittest.main()
