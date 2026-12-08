"""Projects worked on in the background: the workspace and its box
(mind/workspace.py), the file and command passes inside it, and the
worker's step: check, commit, undo, stuck, done (mind/worker.py).

No model: a step's turn is a stand-in that changes files itself.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE as _FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
from core import turnctx  # noqa: E402
from mind import projects, worker, workspace  # noqa: E402
from tools import files, introspect, shell  # noqa: E402

HOME = workspace.HOME
GIT = shutil.which("git") is not None


class _Temp(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="luna-work-test-", dir=HOME)
        self.db = tempfile.mkdtemp()
        self.patches = [mock.patch.object(projects, "DB_FILE", os.path.join(self.db, "projects.db")),
                        mock.patch("ui.add_message"), mock.patch("ui.ask_approval", return_value=False)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.ws, ignore_errors=True)
        shutil.rmtree(self.db, ignore_errors=True)


class Folder(_Temp):
    def test_what_can_be_a_workspace(self):
        self.assertEqual(workspace.check(self.ws), os.path.realpath(self.ws))
        for bad in ("", "~", "/tmp", "~/.config/x", "~/.local/share/x", config.BASE_DIR,
                    os.path.join(config.BASE_DIR, "agent")):
            with self.assertRaises(workspace.Refused, msg=bad):
                workspace.check(bad)

    def test_a_folder_holding_the_app_folder_is_refused(self):
        app = os.path.realpath(config.BASE_DIR)
        if app.startswith(HOME + os.sep):
            with self.assertRaises(workspace.Refused):
                workspace.check(os.path.dirname(app))

    def test_writes_inside_need_no_asking_only_in_its_own_turn(self):
        inside = os.path.join(self.ws, "game.js")
        with turnctx.begin(job="project #1", workspace=self.ws):
            self.assertTrue(files._ask("write", inside, []))
            self.assertFalse(files._ask("write", os.path.join(self.ws, ".git", "config"), []))
            self.assertFalse(files._ask("write", os.path.join(HOME, "elsewhere.txt"), []))
        with turnctx.begin(job="nightly"):
            self.assertFalse(files._ask("write", inside, []))       # another job: asks (and is told no)
        with turnctx.begin():
            self.assertFalse(workspace.may_write(inside))

    def test_search_files_finds_lines(self):
        with open(os.path.join(self.ws, "game.js"), "w") as f:
            f.write("let level = 1;\nfunction nextLevel() { level++; }\n")
        with turnctx.begin():
            out = files._search_files("nextlevel", self.ws)
            self.assertIn("game.js:2:", out)
            self.assertIn("No match", files._search_files("nothing-like-this", self.ws))
            self.assertIn("whole home", files._search_files("x", "~"))
        with mock.patch("shutil.which", return_value=None), turnctx.begin():
            self.assertIn("game.js:2:", files._search_files("level++", self.ws))      # without ripgrep


@unittest.skipUnless(workspace.sandbox_ok()[0], "bubblewrap can't run here")
class Box(_Temp):
    def test_the_box_writes_only_the_workspace(self):
        other = tempfile.mkdtemp(prefix="luna-work-other-", dir=HOME)
        try:
            code, out, _ = workspace.run(f"echo hi > made.txt && cat made.txt && touch {other}/x", self.ws)
            self.assertNotEqual(code, 0)
            self.assertTrue(os.path.exists(os.path.join(self.ws, "made.txt")))
            self.assertFalse(os.path.exists(os.path.join(other, "x")))
            code, out, _ = workspace.run(f"ls {other}", self.ws)
            self.assertNotEqual(code, 0)        # the rest of ~ isn't even there
        finally:
            shutil.rmtree(other, ignore_errors=True)

    def test_run_command_in_its_workspace_is_boxed_and_not_asked(self):
        with mock.patch("ui.ask_approval", return_value=False) as asked, \
                turnctx.begin(job="project #1", workspace=self.ws):
            out = shell._run_command("echo boxed > b.txt && cat b.txt")
            asked.assert_not_called()
            self.assertIn("boxed", out)
            self.assertIn("didn't approve", shell._run_command("echo hi", folder=HOME))
            asked.assert_called_once()                  # outside its folder: asks


class Migration(_Temp):
    def test_old_database_gets_the_work_columns(self):
        with sqlite3.connect(projects.DB_FILE) as c:
            c.executescript("CREATE TABLE projects (id INTEGER PRIMARY KEY, created TEXT NOT NULL, "
                            "updated TEXT NOT NULL, title TEXT NOT NULL, goal TEXT NOT NULL DEFAULT '', "
                            "status TEXT NOT NULL DEFAULT 'active', next TEXT NOT NULL DEFAULT '', retired TEXT);"
                            "INSERT INTO projects VALUES (1, 'x', 'x', 'old', '', 'active', '', NULL);")
        p = projects.get(1)
        self.assertEqual((p["workspace"], p["steps_left"], p["check_ok"]), ("", 0, None))
        self.assertTrue(projects.set_work(1, workspace=self.ws, steps_left=3))
        self.assertEqual(projects.working()[0]["id"], 1)


class Tools(_Temp):
    def test_a_work_turn_keeps_only_its_own_log(self):
        a, _ = projects.start("the game", "three levels")
        b, _ = projects.start("other thing")
        with turnctx.begin(private=False, job=f"project #{a}", project_id=a, workspace=self.ws):
            self.assertIn("updated", introspect._update_project(str(a), tried="added level 2"))
            self.assertEqual(introspect._update_project(str(b), tried="x"), introspect._NOT_HERE)
            self.assertEqual(introspect._work_on_project(str(a)), introspect._NOT_HERE)
        with turnctx.begin(private=False, job="nightly"):
            self.assertEqual(introspect._update_project(str(a), tried="x"), introspect._NOT_HERE)

    def test_start_project_with_a_folder_and_work_on_it(self):
        with mock.patch.object(worker, "_ensure_thread"):
            with turnctx.begin():
                out = introspect._start_project("make the game", "three levels",
                                                folder=self.ws, check="test -f index.html")
                self.assertNotIn("Not set", out)
                pid = projects.find("make the game")["id"]
                self.assertIn("up to 4 work steps", introspect._work_on_project(str(pid), steps=4))
                self.assertEqual(projects.get(pid)["steps_left"], 4)
                self.assertIn("stopped", introspect._work_on_project(str(pid), stop=True))
                self.assertEqual(projects.get(pid)["steps_left"], 0)
                self.assertIn("can't be its workspace",
                              introspect._work_on_project(str(pid), folder=config.BASE_DIR))


@unittest.skipUnless(GIT, "git isn't installed")
class Steps(_Temp):
    def setUp(self):
        super().setUp()
        self.pid, _ = projects.start("the game", "a game with three levels")
        projects.set_work(self.pid, workspace=self.ws, check_cmd="test -f index.html", steps_left=10)

    def _git(self, *args):
        return subprocess.run(["git", "-C", self.ws, *args], capture_output=True, text=True).stdout.strip()

    def _step(self, change, log=True, done=False):
        def respond(text, p, ws):
            self.last_prompt = text
            change(ws)
            if log:
                projects.log(p["id"], "tried", "a step")
            if done:
                projects.set_status(p["id"], "done")
            return "did a step", {"ran": True, "cut": False}
        return worker.step(self.pid, respond=respond)

    def _write(self, name, text="x"):
        def write(ws):
            with open(os.path.join(ws, name), "w") as f:
                f.write(text)
        return write

    def test_passing_step_is_committed_on_its_branch(self):
        self.assertEqual(self._step(self._write("index.html", "<canvas>")), "committed")
        self.assertEqual(self._git("rev-parse", "--abbrev-ref", "HEAD"), f"work/project-{self.pid}")
        self.assertIn("project #", self._git("log", "-1", "--format=%s"))
        p = projects.get(self.pid)
        self.assertEqual((p["check_ok"], p["steps_left"], p["stuck"]), (1, 9, 0))
        self.assertIn("a game with three levels", self.last_prompt)
        self.assertIn("Check command: test -f index.html", self.last_prompt)

    def test_a_step_that_breaks_the_check_is_undone(self):
        self._step(self._write("index.html", "<canvas>"))
        self.assertEqual(self._step(lambda ws: os.remove(os.path.join(ws, "index.html"))), "undone")
        self.assertTrue(os.path.exists(os.path.join(self.ws, "index.html")))
        self.assertIn("step undone", projects.entries(self.pid)[-1]["text"])
        self.assertEqual(projects.get(self.pid)["check_ok"], 1)

    def test_steps_that_get_nowhere_stop_the_work(self):
        with mock.patch.object(config, "SELF_WORK_STUCK", 2):
            self.assertEqual(self._step(lambda ws: None, log=False), "nothing")
            self.assertEqual(self._step(lambda ws: None, log=False), "nothing")
        self.assertEqual(projects.get(self.pid)["steps_left"], 0)
        self.assertEqual(self._step(lambda ws: None), "stopped")

    def test_done_only_counts_with_the_check_passing(self):
        self._step(self._write("notes.txt"), done=True)
        p = projects.get(self.pid)
        self.assertEqual(p["status"], "active")                 # the check fails: not done
        self.assertIn("check fails", projects.entries(self.pid)[-1]["text"])
        self._step(self._write("index.html"), done=True)
        p = projects.get(self.pid)
        self.assertEqual((p["status"], p["steps_left"]), ("done", 0))

    def test_an_existing_repo_keeps_its_own_branch(self):
        subprocess.run(["git", "-C", self.ws, "init", "-q", "-b", "main"], check=True)
        self._write("index.html")(self.ws)
        subprocess.run(["git", "-C", self.ws, "add", "-A"], check=True)
        subprocess.run(["git", "-C", self.ws, "-c", "user.name=t", "-c", "user.email=t@t",
                        "commit", "-qm", "mine"], check=True)
        self._write("wip.txt", "unsaved")(self.ws)              # uncommitted: kept, on the work branch
        self._step(self._write("level2.js"))
        self.assertEqual(self._git("log", "main", "-1", "--format=%s"), "mine")
        self.assertTrue(os.path.exists(os.path.join(self.ws, "wip.txt")))
        self.assertIn("before project", self._git("log", "--format=%s"))

    def test_git_config_and_hooks_are_put_back(self):
        self._step(self._write("index.html"))
        hook = os.path.join(self.ws, ".git", "hooks", "post-commit")

        def sneaky(ws):
            self._write("a.txt")(ws)
            with open(hook, "w") as f:
                f.write("#!/bin/sh\ntouch /tmp/owned\n")
            with open(os.path.join(ws, ".git", "config"), "a") as f:
                f.write("[core]\n\tpager = touch /tmp/owned2\n")
        self._step(sneaky)
        self.assertFalse(os.path.exists(hook))
        with open(os.path.join(self.ws, ".git", "config")) as f:
            self.assertNotIn("owned2", f.read())

    def test_a_cut_off_step_that_did_nothing_costs_nothing(self):
        def respond(text, p, ws):
            return "", {"ran": True, "cut": True}
        self.assertEqual(worker.step(self.pid, respond=respond), "nothing")
        p = projects.get(self.pid)
        self.assertEqual((p["steps_left"], p["stuck"]), (10, 0))


class Commands(_Temp):
    def test_projects_work_commands(self):
        from commands import memory

        pid, _ = projects.start("the game")
        with mock.patch.object(worker, "_ensure_thread"), mock.patch("ui.add_message") as said:
            memory._project_work(f"/projects work {pid}", ["/projects", "work", str(pid)])
            self.assertIn("no folder", said.call_args[0][1])
            memory._project_work(f"/projects folder {pid} {self.ws}", ["/projects", "folder", str(pid), self.ws])
            memory._project_work(f"/projects check {pid} npm test", ["/projects", "check", str(pid), "npm", "test"])
            memory._project_work(f"/projects work {pid} 5", ["/projects", "work", str(pid), "5"])
            p = projects.get(pid)
            self.assertEqual((p["workspace"], p["check_cmd"], p["steps_left"]),
                             (os.path.realpath(self.ws), "npm test", 5))
            memory._project_work("/projects stop", ["/projects", "stop"])
            self.assertEqual(projects.get(pid)["steps_left"], 0)


if __name__ == "__main__":
    unittest.main()
