"""Her projects and recipes on the memory page (memory-manager/manager.py),
and what it needs from mind/projects.py and mind/skills.py: edit, delete
(only once dropped or forgotten), and undoing a note marked wrong."""
import importlib.util
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

from mind import projects, skills  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        for p in (mock.patch.object(projects, "DB_FILE", os.path.join(self.dir, "projects.db")),
                  mock.patch.object(skills, "DB_FILE", os.path.join(self.dir, "skills.db")),
                  mock.patch.object(skills, "find_same", lambda name, when: None)):
            p.start()
            self.addCleanup(p.stop)
        spec = importlib.util.spec_from_file_location("manager_work", os.path.join(ROOT, "memory-manager", "manager.py"))
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)


class Projects(Base):
    def test_a_wrong_note_is_never_in_her_prompt_and_can_be_undone(self):
        pid, _ = projects.start("Luna's website", "a page about her")
        projects.log(pid, "found", "the lab is upstairs")
        projects.log(pid, "tried", "the banner in index.html")
        note = projects.entries(pid)[0]["id"]
        self.assertTrue(projects.mark_wrong(note))
        self.assertNotIn("upstairs", projects.prompt_block())        # it used to come along as "wrong: ..."
        self.assertIn("banner", projects.prompt_block())
        self.assertEqual(projects.entries(pid)[0]["was"], "found")
        self.assertTrue(projects.right(note))
        self.assertEqual(projects.entries(pid)[0]["kind"], "found")
        self.assertFalse(projects.right(note))                       # not wrong any more

    def test_an_old_database_gets_the_column(self):
        path = os.path.join(self.dir, "projects.db")
        with sqlite3.connect(path) as c:
            c.executescript("CREATE TABLE projects (id INTEGER PRIMARY KEY, created TEXT NOT NULL, updated TEXT NOT NULL,"
                            " title TEXT NOT NULL, goal TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active',"
                            " next TEXT NOT NULL DEFAULT '', retired TEXT);"
                            "CREATE TABLE entries (id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, at TEXT NOT NULL,"
                            " kind TEXT NOT NULL, text TEXT NOT NULL);"
                            "INSERT INTO projects VALUES (1, 'x', 'x', 'old', '', 'active', '', NULL);"
                            "INSERT INTO entries VALUES (1, 1, 'x', 'wrong', 'marked before undo existed');")
        self.assertEqual(projects.entries(1)[0]["was"], None)
        self.assertTrue(projects.right(1))
        self.assertEqual(projects.entries(1)[0]["kind"], "note")

    def test_the_page_steers_them(self):
        a = self.m._apply
        a("pj_start", {"title": "Fix the Mac audio", "goal": "her voice plays on the iMac"})
        pid = projects.projects()[0]["id"]
        a("pj_note", {"id": pid, "kind": "found", "text": "44.1 kHz plays fine"})
        a("pj_note", {"id": pid, "kind": "next", "text": "ask whether she heard it"})
        p = projects.get(pid)
        self.assertEqual(p["next"], "ask whether she heard it")
        self.assertEqual([e["kind"] for e in projects.entries(pid)], ["found"])
        a("pj_edit", {"id": pid, "title": "Mac audio", "goal": "plays on the iMac", "next": ""})
        self.assertEqual((projects.get(pid)["title"], projects.get(pid)["next"]), ("Mac audio", ""))
        with self.assertRaises(ValueError):
            a("pj_edit", {"id": pid, "title": " ", "goal": "", "next": ""})
        a("pj_status", {"id": pid, "status": "paused"})
        self.assertEqual(projects.get(pid)["status"], "paused")
        with self.assertRaises(ValueError):
            a("pj_delete", {"id": pid})                              # drop it first
        a("pj_drop", {"id": pid})
        a("pj_restore", {"id": pid})
        a("pj_drop", {"id": pid})
        a("pj_delete", {"id": pid})
        self.assertIsNone(projects.get(pid))
        self.assertEqual(projects.entries(pid), [])

    def test_a_games_project_keeps_its_name(self):
        a = self.m._apply
        z = projects.game_project("zork")
        with self.assertRaises(ValueError) as e:
            a("pj_edit", {"id": z, "title": "my zork run"})
        self.assertIn("keeps its name", str(e.exception))
        a("pj_edit", {"id": z, "title": "Zork playthrough", "goal": "get all 20 treasures"})   # the rest edits fine
        self.assertEqual(projects.game_project("zork"), z)
        pid, _ = projects.start("site work")
        with self.assertRaises(ValueError):
            a("pj_edit", {"id": pid, "title": "Minecraft world"})      # nor take a game's name
        game = {p["id"]: p["game"] for p in self.m.projects_state()["list"]}
        self.assertEqual((game[z], game[pid]), (True, False))      # the page greys out a game's name

    def test_clearing_the_plan_touches_nothing_else(self):
        pid, _ = projects.start("site work", "the old goal")
        projects.set_next(pid, "add the banner")
        projects.edit(pid, goal="a goal she changed meanwhile")
        self.m._apply("pj_edit", {"id": pid, "next": ""})
        self.assertEqual((projects.get(pid)["goal"], projects.get(pid)["next"]), ("a goal she changed meanwhile", ""))

    def test_starting_one_she_has_says_so(self):
        self.assertEqual(self.m._apply("pj_start", {"title": "site work"}), "started")
        self.assertEqual(self.m._apply("pj_start", {"title": "Site Work"}), "picked up the one with that name")
        self.assertEqual(len(projects.projects()), 1)

    def test_state_has_the_whole_log(self):
        pid, _ = projects.start("Zork playthrough")
        for i in range(40):
            projects.log(pid, "note", f"room {i}")
        st = self.m.projects_state()
        self.assertTrue(st["on"])
        self.assertEqual(len(st["list"][0]["log"]), 40)
        self.assertIn("next", st["kinds"])


class Recipes(Base):
    def test_the_page_adds_fixes_and_forgets(self):
        a = self.m._apply
        a("rc_add", {"name": "check the voice server", "when": "is kokoro running",
                     "steps": "1. curl the health page\n2. tail the log if it's down"})
        r = skills.skills()[0]
        self.assertEqual(r["steps"], ["curl the health page", "tail the log if it's down"])
        with self.assertRaises(ValueError) as e:
            a("rc_edit", {"id": r["id"], "name": "check the voice server", "when": "is kokoro running",
                          "steps": "only one"})
        self.assertIn("two steps", str(e.exception))
        a("rc_edit", {"id": r["id"], "name": "voice server check", "when": "is kokoro running",
                      "steps": "curl it\nread the log\ntell him"})
        self.assertEqual(skills.get(r["id"])["steps"][2], "tell him")
        with self.assertRaises(ValueError):
            a("rc_delete", {"id": r["id"]})                          # forget it first
        a("rc_forget", {"id": r["id"]})
        self.assertEqual(skills.skills(), [])
        a("rc_restore", {"id": r["id"]})
        a("rc_forget", {"id": r["id"]})
        a("rc_delete", {"id": r["id"]})
        self.assertIsNone(skills.get(r["id"]))
        self.assertEqual(self.m.recipes_state()["list"], [])

    def test_adding_the_same_job_says_so(self):
        a = self.m._apply
        a("rc_add", {"name": "check the voice server", "when": "is kokoro running", "steps": "curl it\nread the log"})
        first = skills.skills()[0]
        with mock.patch.object(skills, "find_same", lambda name, when: first):
            with self.assertRaises(ValueError) as e:
                a("rc_add", {"name": "voice server check", "when": "is kokoro up", "steps": "a\nb"})
        self.assertIn("edit that one", str(e.exception))
        self.assertEqual(skills.get(first["id"])["steps"], ["curl it", "read the log"])   # untouched


@unittest.skipUnless(shutil.which("node"), "node isn't installed")
class PageScript(unittest.TestCase):
    def test_the_script_parses(self):
        spec = importlib.util.spec_from_file_location("manager_page", os.path.join(ROOT, "memory-manager", "manager.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        script = re.search(r"<script>(.*)</script>", m.PAGE, re.S).group(1)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(script)
        self.addCleanup(os.remove, f.name)
        res = subprocess.run(["node", "--check", f.name], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        tabs = re.search(r"function showTab.*?\]", m.PAGE, re.S).group(0)
        for tab in ("projects", "retired"):
            self.assertIn(f'data-tab="{tab}"', m.PAGE)
            self.assertIn(f'"{tab}"', tabs)
        self.assertNotIn('data-tab="recipes"', m.PAGE)          # on the Projects page now
        nav = re.search(r'<nav id="tabs">(.*?)</nav>', m.PAGE, re.S).group(1)
        self.assertLess(nav.index('"#retired"'), nav.index('"#concluded"'))    # retired facts sit by the facts


if __name__ == "__main__":
    unittest.main()
