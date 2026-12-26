"""Projects worked on in the background: the workspace and its box
(mind/workspace.py), the file and command passes inside it, and the
worker's step: check, commit, undo, stuck, done (mind/worker.py).

No model: a step's turn is a stand-in that changes files itself.

    python -m unittest discover tests        (from the repo folder)
"""
import json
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
from tests.by_step import by_step  # noqa: E402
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

    def test_the_harness_environment_stays_out_of_the_box(self):
        with mock.patch.dict(os.environ, {"LUNA_TEST_SECRET": "hunter2"}):
            code, out, _ = workspace.run("echo [$LUNA_TEST_SECRET] $HOME; command -v bash", self.ws)
        self.assertEqual(code, 0, out)
        self.assertIn("[] " + HOME, out)                 # gone, and programs still found on PATH

    def test_run_command_in_its_workspace_is_boxed_and_not_asked(self):
        with mock.patch("ui.ask_approval", return_value=False) as asked, \
                turnctx.begin(job="project #1", workspace=self.ws):
            out = shell._run_command("echo boxed > b.txt && cat b.txt")
            asked.assert_not_called()
            self.assertIn("boxed", out)
            self.assertIn("didn't approve", shell._run_command("echo hi", folder=HOME))
            asked.assert_called_once()                  # outside its folder: asks


@unittest.skipUnless(shutil.which("node"), "node isn't installed")
class WebCheck(_Temp):
    def page(self, script):
        with open(os.path.join(self.ws, "index.html"), "w") as f:
            f.write('<!doctype html><body><canvas id="c" width="300" height="200"></canvas><p id="score"></p>'
                    f'<button onclick="again()">again</button><script>{script}</script></body>')
        return workspace.run(workspace.check_command("web"), self.ws, timeout=60)

    def test_a_game_that_runs_passes(self):
        code, out, _ = self.page("const ctx = document.getElementById('c').getContext('2d'); let x = 0, keys = {};"
                                 "addEventListener('keydown', e => keys[e.code] = true); function again() { x = 0; }"
                                 "function loop() { if (keys.ArrowRight) x++; ctx.fillRect(x, 0, 9, 9);"
                                 "document.getElementById('score').textContent = x; requestAnimationFrame(loop); } loop();")
        self.assertEqual(code, 0, out)

    def test_what_crashes_fails_with_its_line(self):
        code, out, _ = self.page("let player = {x: 0};\nfunction loop() { requestAnimationFrame(loop); }\n"
                                 "addEventListener('keydown', e => { if (e.code === 'Space') projectiles.push(1); });\nloop();")
        self.assertEqual(code, 1)
        self.assertIn("projectiles is not defined", out)
        self.assertIn("line 3", out)
        self.assertIn("calls again, which isn't a function", out)

    def test_a_missing_element_and_a_missing_file(self):
        code, out, _ = self.page("document.getElementById('message').textContent = 'hi';")
        self.assertIn("no element with id=\"message\"", out)
        with open(os.path.join(self.ws, "game.html"), "w") as f:
            f.write('<script src="assets/js/main.js"></script>')
        code, out, _ = workspace.run(workspace.check_command("web"), self.ws, timeout=60)
        self.assertIn('main.js" - that file doesn\'t exist', out)

    def test_ids_a_script_makes_itself_are_fine(self):
        code, out, _ = self.page("document.body.innerHTML += '<div id=\\\"hud\\\"></div>';"
                                 "const hud = document.getElementById('hud'); function again() {}")
        self.assertNotIn("hud", out)

    def test_the_check_is_named_and_read_only_in_the_box(self):
        self.assertEqual(workspace.check_command("npm test"), "npm test")
        self.assertIn("web.js", workspace.check_command(" Web "))
        if workspace.sandbox_ok()[0]:
            code, _out, _ = workspace.run(f"touch {workspace.CHECKS_IN_BOX}/x", self.ws)
            self.assertNotEqual(code, 0)


class Migration(_Temp):
    def test_old_database_gets_the_work_columns(self):
        with sqlite3.connect(projects.DB_FILE) as c:
            c.executescript("CREATE TABLE projects (id INTEGER PRIMARY KEY, created TEXT NOT NULL, "
                            "updated TEXT NOT NULL, title TEXT NOT NULL, goal TEXT NOT NULL DEFAULT '', "
                            "status TEXT NOT NULL DEFAULT 'active', next TEXT NOT NULL DEFAULT '', retired TEXT);"
                            "INSERT INTO projects VALUES (1, 'x', 'x', 'old', '', 'active', '', NULL);")
        p = projects.get(1)
        self.assertEqual((p["workspace"], p["steps_left"], p["check_ok"], p["role"]), ("", 0, None, ""))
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
                                                folder=self.ws, check="test -f index.html",
                                                role="a game designer")
                self.assertNotIn("Not set", out)
                pid = projects.find("make the game")["id"]
                self.assertEqual(projects.get(pid)["role"], "a game designer")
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
            with by_step(ws):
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

    def _new_test_setup(self):
        # a check script that reads test cases: every file named in tests/cases.txt must exist
        os.makedirs(os.path.join(self.ws, "tests"), exist_ok=True)
        with open(os.path.join(self.ws, "tests", "run.sh"), "w") as f:
            f.write('while read -r n; do [ -z "$n" ] || test -f "$n" || { echo "missing $n"; exit 1; }; done < tests/cases.txt\n')
        projects.set_work(self.pid, check_cmd="sh tests/run.sh")
        def base(ws):
            open(os.path.join(ws, "tests", "cases.txt"), "w").write("index.html\n")
            open(os.path.join(ws, "index.html"), "w").write("<canvas>")
        self.assertEqual(self._step(base), "committed")

    def _traced_step(self, trace, log=False):
        def respond(text, p, ws):
            if log:
                projects.log(p["id"], "tried", "wrote its own note")
            return "", {"ran": True, "cut": False, "trace": trace}
        return worker.step(self.pid, respond=respond)

    def test_a_step_cut_off_before_its_notes_leaves_its_last_thought(self):
        # 2026-12-22: a step's last thought was the accumulator, it ran out of rounds, and the
        # next step started over and chased something else
        long = "reading the loop again. " * 30 + "the accumulator starts as NaN because loop() gets no timestamp"
        trace = [{"think": "first I'll read game.js", "calls": [{"name": "read_file", "args": '{"path": "~/site/game.js"}'}]},
                 {"think": long, "calls": [{"name": "try_page", "args": '{"page": "game.html", "steps": ["hold Arr'}]}]
        self._traced_step(trace)
        note = projects.entries(self.pid)[-1]
        self.assertEqual(note["kind"], "tried")
        self.assertTrue(note["text"].startswith("Ended before writing notes. Last thought: \u2026"), note["text"])
        self.assertIn("no timestamp", note["text"])                      # the end of the thought, where it got to
        self.assertIn("read_file(~/site/game.js), try_page(game.html)", note["text"])   # even from cut-off JSON
        self.assertLessEqual(len(note["text"]), projects.MAX_ENTRY)
        self.assertIn("no timestamp", worker.prompt(projects.get(self.pid), self.ws))   # and the next step sees it

    def test_a_drifting_last_round_isnt_carried_over(self):
        # 2026-12-23: seven good rounds on a shell script, then a final round about a React bug nobody had
        trace = [{"think": "Let me test a couple more, then I'll update the project.",
                  "calls": [{"name": "run_command", "args": '{"command": "./luna_cats.sh play 3"}'}]},
                 {"think": "I need to figure out why a React component isn't updating with useEffect.", "calls": []}]
        self._traced_step(trace)
        note = projects.entries(self.pid)[-1]["text"]
        self.assertIn("Last thought: Let me test a couple more", note)
        self.assertNotIn("React", note)
        self.assertIn("run_command(./luna_cats.sh play 3)", note)

    def test_no_thought_with_a_call_leaves_just_what_it_did(self):
        self._traced_step([{"think": "", "calls": [{"name": "read_file", "args": '{"path": "a.js"}'}]},
                           {"think": "a stray thought at the end", "calls": []}])
        note = projects.entries(self.pid)[-1]["text"]
        self.assertEqual(note, "Ended before writing notes. Last did: read_file(a.js).")

    def test_a_step_that_wrote_its_own_notes_gets_nothing_added(self):
        self._traced_step([{"think": "done", "calls": []}], log=True)
        self.assertNotIn("Ended before writing notes", " ".join(e["text"] for e in projects.entries(self.pid)))

    def test_a_new_test_that_catches_a_bug_is_kept_with_the_fix(self):
        # step 32 that night: it fixed movement and added a hold-left test; the test failed and the
        # whole step, fix included, was undone. A test that fails for the right reason is kept.
        self._new_test_setup()
        def fix_and_test(ws):
            open(os.path.join(ws, "index.html"), "w").write("<canvas id=game>")      # the fix
            open(os.path.join(ws, "tests", "cases.txt"), "a").write("levels.js\n")  # a test for what's missing
        self.assertEqual(self._step(fix_and_test), "kept")
        self.assertEqual(open(os.path.join(self.ws, "index.html")).read(), "<canvas id=game>")
        self.assertIn("levels.js", open(os.path.join(self.ws, "tests", "cases.txt")).read())
        p = projects.get(self.pid)
        self.assertEqual(p["check_ok"], 0)
        self.assertIn("caught a bug in the code", projects.entries(self.pid)[-1]["text"])
        self.assertIn("make the new failing test pass", p["next"])
        self.assertEqual(self._git("status", "--porcelain"), "")                      # committed, stash empty
        self.assertEqual(self._git("stash", "list"), "")

    def test_a_new_test_that_can_never_run_is_kept_but_the_test_is_next(self):
        # 2026-12-23: "release Space" isn't a try_page step; the test failed whatever the code did,
        # and three steps tried to fix the code to make it pass
        self._new_test_setup()
        def bad_test(ws):
            open(os.path.join(ws, "tests", "cases.txt"), "a").write("levels.js\n")
        with mock.patch.object(worker, "_malformed",
                               return_value=["game.html: 'release Space': unknown step 'release'"]):
            self.assertEqual(self._step(bad_test), "kept")
        p = projects.get(self.pid)
        self.assertIn("fix the page test that can't run as written", p["next"])
        self.assertIn("it's the test that needs fixing, not the code", projects.entries(self.pid)[-1]["text"])

    def test_breaking_the_old_tests_is_still_undone_new_test_or_not(self):
        self._new_test_setup()
        def break_and_test(ws):
            os.remove(os.path.join(ws, "index.html"))                                   # breaks an old test
            open(os.path.join(ws, "tests", "cases.txt"), "a").write("levels.js\n")
        self.assertEqual(self._step(break_and_test), "undone")
        self.assertTrue(os.path.exists(os.path.join(self.ws, "index.html")))

    def test_breaking_the_check_script_itself_isnt_a_found_bug(self):
        self._new_test_setup()
        def break_script(ws):
            open(os.path.join(ws, "tests", "run.sh"), "w").write("exit 1\n")
        self.assertEqual(self._step(break_script), "undone")

    def test_a_step_that_breaks_the_check_is_undone(self):
        self._step(self._write("index.html", "<canvas>"))
        self.assertEqual(self._step(lambda ws: os.remove(os.path.join(ws, "index.html"))), "undone")
        self.assertTrue(os.path.exists(os.path.join(self.ws, "index.html")))
        self.assertIn("step undone", projects.entries(self.pid)[-1]["text"])
        self.assertEqual(projects.get(self.pid)["check_ok"], 1)

    def test_your_next_step_comes_before_its_own_plan(self):
        # 2026-12-23: its old plan (test the jumps) kept winning over "fix movement first"
        from mind import plan
        plan.update(self.pid, steps=["test the jumps", "split game.js"])
        projects.edit(self.pid, next_step="fix movement first")
        p = projects.get(self.pid)
        self.assertEqual(p["next_by"], "you")
        told = worker.prompt(p, self.ws)
        self.assertIn("Do this first (the user set it, and it comes before your plan): fix movement first", told)
        self.assertNotIn("Planned next step", told)
        self.assertIn("Your plan comes after the step above", told)
        projects.edit(self.pid, title="the game, renamed")          # saving the form again: still yours
        self.assertEqual(projects.get(self.pid)["next_by"], "you")
        projects.set_next(self.pid, "test the jumps")              # its own update_project: back to normal
        p = projects.get(self.pid)
        self.assertEqual(p["next_by"], "")
        told = worker.prompt(p, self.ws)
        self.assertIn("Planned next step: test the jumps", told)
        self.assertNotIn("Do this first", told)

    def test_a_next_step_from_the_harness_comes_first_too(self):
        projects.set_next(self.pid, "make the new failing test pass", by="harness")
        told = worker.prompt(projects.get(self.pid), self.ws)
        self.assertIn("Do this first (the check or a review found it", told)
        projects.set_next(self.pid, "")
        self.assertEqual(projects.get(self.pid)["next_by"], "")

    def test_the_step_after_an_undone_one_sees_what_it_changed(self):
        self._step(self._write("index.html", "<canvas>"))
        def breaks(ws):
            os.remove(os.path.join(ws, "index.html"))
            open(os.path.join(ws, "game.js"), "w").write("function loop() {}\nloop();\n")
        self.assertEqual(self._step(breaks), "undone")
        p = projects.get(self.pid)
        self.assertIn("deleted file mode", p["undone"])                 # what it did, as a diff
        self.assertIn("+loop();", p["undone"])                          # new files too
        told = worker.prompt(p, self.ws)
        self.assertIn("The last step was undone", told)
        self.assertIn("don't put it back as it was", told)
        self.assertIn("+loop();", told)
        self._step(self._write("notes.txt"))                            # the next step: shown once, then gone
        self.assertEqual(projects.get(self.pid)["undone"], "")
        self.assertNotIn("The last step was undone", worker.prompt(projects.get(self.pid), self.ws))

    def test_a_long_undone_change_is_cut_to_fit(self):
        self._step(self._write("index.html", "<canvas>"))
        def breaks(ws):
            os.remove(os.path.join(ws, "index.html"))
            open(os.path.join(ws, "big.js"), "w").write("\n".join(f"line {i} " + "x" * 60 for i in range(400)))
        self._step(breaks)
        undone = projects.get(self.pid)["undone"]
        self.assertLessEqual(len(undone), projects.UNDONE_MAX)
        self.assertIn("(the rest of the change was cut)", undone)

    def test_each_step_is_written_down_for_its_changes_tab(self):
        self.assertEqual(self._step(self._write("index.html", "<canvas>\n<p>\n")), "committed")
        committed = self._git("rev-parse", "HEAD")[:12]
        self.assertEqual(self._step(lambda ws: os.remove(os.path.join(ws, "index.html"))), "undone")
        self.assertEqual(self._step(lambda ws: None, log=False), "nothing")
        last, undone, first = projects.steps(self.pid)
        self.assertEqual([s["n"] for s in (first, undone, last)], [1, 2, 3])
        self.assertEqual(first["outcome"], "committed")
        self.assertEqual(first["commit"], committed)
        self.assertEqual(first["files"], [["index.html", 2, 0]])
        self.assertEqual((first["added"], first["check_ok"], first["said"]), (2, 1, "a step"))
        # undone: what it changed, as it was before the undo, and the check that failed
        self.assertEqual((undone["outcome"], undone["commit"], undone["check_ok"]), ("undone", "", 0))
        self.assertEqual(undone["files"], [["index.html", 0, 2]])
        self.assertEqual((last["outcome"], last["files"]), ("nothing", []))

    def test_the_steps_on_the_logs_tab_and_in_the_terminal(self):
        from commands import memory
        from web import projects_web

        self._step(self._write("index.html", "<canvas>\n"))
        row = next(r for r in projects_web.listing()["projects"] if r["id"] == self.pid)
        self.assertEqual(row["n_steps"], 1)                    # the card: counts, its Logs button
        self.assertNotIn("steps", row)                         # not sent with every refresh
        ok, h = projects_web._act({"action": "history", "id": self.pid})
        self.assertTrue(ok)
        step = h["steps"][0]
        self.assertEqual((step["n"], step["outcome"], step["added"], step["files"]), (1, "committed", 1, [["index.html", 1, 0]]))
        self.assertTrue(step["ts"].startswith(step["at"][:10]))   # the full time, to put its notes with it
        self.assertEqual(row["n_log"], len(h["log"]))
        out = memory._changes(projects.get(self.pid), projects.steps(self.pid))
        self.assertIn("step 1", out)
        self.assertIn("committed", out)
        self.assertIn("+1 -0 in 1 file", out)
        self.assertIn("+1 -0  index.html", out)

    def test_how_it_was_worked_out_and_what_it_asked_are_kept(self):
        from plugins import ask
        trace = [{"think": "the canvas is missing", "said": "", "calls": [
            {"name": "write_file", "args": '{"path": "index.html"}', "result": "Wrote index.html"}]},
                 {"think": "", "said": "Added the canvas.", "calls": []}]
        asked = {"at": "2999-01-01T00:00:00", "provider": "claude", "model": "m", "who": "on its own, stuck",
                 "why": "the check keeps failing", "question": "why?", "answer": "because", "ok": True,
                 "seconds": 1.0, "project": self.pid}

        def respond(text, p, ws):
            with open(os.path.join(ws, "index.html"), "w") as f:
                f.write("<canvas>")
            projects.log(p["id"], "tried", "a step")
            return "Added the canvas.", {"ran": True, "cut": False, "trace": trace, "calls": 1}
        with mock.patch.object(ask, "recent", return_value=[dict(asked, project=self.pid + 1), asked]):
            worker.step(self.pid, respond=respond)
        step = projects.steps(self.pid)[0]
        self.assertEqual(step["trace"], trace)
        self.assertEqual([a["question"] for a in step["asks"]], ["why?"])     # this project's, this step's
        from commands import memory
        out = memory._changes(projects.get(self.pid), projects.steps(self.pid))
        self.assertIn("asked claude (m): why?", out)
        self.assertIn("why: the check keeps failing", out)

    def test_the_logs_tab_history(self):
        from plugins import ask
        from web import projects_web

        projects.log(self.pid, "found", "a note")
        ok, h = projects_web._act({"action": "history", "id": self.pid})
        self.assertEqual([e["text"] for e in h["log"]][-1], "a note")
        self.assertEqual(projects_web._act({"action": "history", "id": 99999}), (False, "no such project"))
        asked = [{"at": "2026-12-22T18:02:30", "provider": "claude", "model": "m", "question": "first?", "answer": "a",
                  "ok": True, "seconds": 1.0, "project": self.pid},
                 {"at": "2026-12-22T19:10:00", "provider": "claude", "model": "m", "question": "second?", "answer": "b",
                  "ok": True, "seconds": 1.0, "project": None}]
        with mock.patch.object(ask, "recent", return_value=asked):
            ok, h = projects_web._act({"action": "history", "id": "asks"})
        self.assertEqual([a["question"] for a in h["asks"]], ["second?", "first?"])     # newest first
        self.assertEqual(h["asks"][1]["project"], self.pid)

    def test_a_job_gets_its_whole_tool_list_unrouted(self):
        # routed, a work step told about ask_bigger_model found it hidden ("hidden: Ask a bigger model")
        from core import turnctx
        from llm import turns
        with turnctx.begin(source="job:project #1", job="project #1"):
            self.assertIsNone(turns._routing_query("a long step prompt", worker.WORK_TOOLS))
            self.assertEqual(turns._routing_query("hi", None), "hi")
        self.assertEqual(turns._routing_query("hi", worker.WORK_TOOLS), "hi")     # a guest's chat turn still routes

    def test_a_stuck_step_is_offered_both_ways_out(self):
        from plugins import ask
        p = projects.get(self.pid)
        with mock.patch.object(ask, "why_not_for_work", return_value=""), \
                mock.patch.object(worker, "_can_search", return_value=True):
            told = worker.prompt(dict(p, stuck=1), self.ws)
            self.assertIn("get help from outside: look it up: web_search", told)     # offered, never ordered
            self.assertIn("or ask a bigger model: ask_bigger_model", told)
            self.assertIn("up to 3 questions a step", told)
            self.assertNotIn("last step before the work stops", told)
            self.assertIn("Stuck after trying?", worker.prompt(dict(p, stuck=0, check_ok=1), self.ws))
        said = []
        with mock.patch.object(ask, "why_not_for_work", return_value="/ask auto is off"), \
                mock.patch.object(worker, "_can_search", return_value=True), \
                mock.patch.object(worker.logbook, "info", lambda tag, msg, *a: said.append(msg % a)):
            told = worker.prompt(dict(p, stuck=1), self.ws)
        self.assertNotIn("ask_bigger_model", told)                                  # no ask set up: search only
        self.assertIn("web_search", told)
        self.assertTrue(any("offered a web search (no bigger model: /ask auto is off)" in m for m in said), said)
        with mock.patch.object(ask, "why_not_for_work", return_value="off"), \
                mock.patch.object(worker, "_can_search", return_value=False):
            self.assertNotIn("help from outside", worker.prompt(dict(p, stuck=1), self.ws))   # neither: nothing said

    def test_a_done_step_gets_its_review(self):
        from mind import review
        with mock.patch.object(review, "enabled", return_value=True), \
                mock.patch.object(review, "review", return_value=(False, ["left a console.log in game.js"])):
            self._step(self._write("index.html"), done=True)
        self.assertEqual(projects.steps(self.pid)[0]["review"], "found: left a console.log in game.js")

    def test_steps_that_get_nowhere_stop_the_work(self):
        with mock.patch.object(config, "SELF_WORK_STUCK", 2), mock.patch.object(worker, "_can_search", return_value=False):
            self.assertEqual(self._step(lambda ws: None, log=False), "nothing")
            self.assertEqual(self._step(lambda ws: None, log=False), "nothing")
        self.assertEqual(projects.get(self.pid)["steps_left"], 0)
        self.assertEqual(self._step(lambda ws: None), "stopped")

    def test_notes_alone_dont_get_it_further(self):
        # six steps on 2026-12-22 re-checked the same thing and wrote it down: each one set the count back to 0
        self._step(self._write("index.html"))
        with mock.patch.object(worker, "_can_search", return_value=False), mock.patch.object(worker, "_report") as said:
            self.assertEqual(self._step(lambda ws: None), "kept")
            self.assertEqual(projects.get(self.pid)["stuck"], 1)
            self.assertNotIn("changed no files", self.last_prompt)
            self._step(lambda ws: None)
            self.assertIn("The last step changed no files", self.last_prompt)
            self.assertIn("this project is at 1", self.last_prompt)
            self._step(self._write("a.js"))                                  # a change: from the top
            self.assertEqual(projects.get(self.pid)["stuck"], 0)
            for _ in range(3):
                self._step(lambda ws: None)
        self.assertEqual(projects.get(self.pid)["steps_left"], 0)
        self.assertIn("3 steps in a row that got nowhere", said.call_args[0][1])
        self.assertNotIn("second look", said.call_args[0][1])

    def test_a_step_of_the_plan_finished_is_further(self):
        self._step(self._write("index.html"))
        worker.plan.update(self.pid, steps=["write it", "play it through", "tidy"])
        self._step(lambda ws: None)
        self.assertEqual(projects.get(self.pid)["stuck"], 1)
        self._step(lambda ws: worker.plan.update(self.pid, done=[2]))        # tested it, nothing to change
        self.assertEqual(projects.get(self.pid)["stuck"], 0)
        self._step(lambda ws: worker.plan.update(self.pid, done=[2]))        # the same one again isn't
        self._step(lambda ws: worker.plan.update(self.pid, steps=["another", "plan"]))      # nor is a new plan
        self.assertEqual(projects.get(self.pid)["stuck"], 2)
        os.remove(os.path.join(self.ws, "index.html"))                      # yours, between steps: the check fails now
        projects.set_work(self.pid, check_ok=0, stuck=0)
        self._step(lambda ws: worker.plan.update(self.pid, done=[1]), log=False)
        self.assertEqual(projects.get(self.pid)["stuck"], 1)

    def test_says_done_and_the_review_wont_have_it(self):
        from mind import review
        self._step(self._write("index.html"))
        found = iter([["game.html: no menu"], ["game.js: jumping is too floaty"], ["style.css: a colour nobody asked for"]])
        with mock.patch.object(worker, "_can_search", return_value=False), mock.patch.object(worker, "_report") as said, \
                mock.patch.object(review, "enabled", return_value=True), \
                mock.patch.object(review, "review", side_effect=lambda *a, **k: (False, next(found))):
            for _ in range(3):
                self._step(lambda ws: None, done=True)
        self.assertEqual(projects.get(self.pid)["steps_left"], 0)
        self.assertIn("It says the work is done, but the second look still finds: style.css", said.call_args[0][1])

    def test_cut_off_with_notes_doesnt_count_against_it(self):
        self._step(self._write("index.html"))
        self._step(lambda ws: None)

        def cut(text, p, ws):
            projects.log(p["id"], "tried", "looked")
            return "", {"ran": True, "cut": True}
        worker.step(self.pid, respond=cut)
        self.assertEqual(projects.get(self.pid)["stuck"], 1)

    def test_free_time_steps_can_be_notes(self):
        def respond(text, p, ws):
            self.last_prompt = text
            projects.log(p["id"], "found", "read about cats")
            return "", {"ran": True, "cut": False}
        for _ in range(5):
            projects.set_work(self.pid, steps_left=1, check_cmd="")
            self.assertEqual(worker.step(self.pid, respond=respond, quiet_end=True), "kept")
            self.assertEqual(projects.get(self.pid)["stuck"], 0)

    def test_without_git_too(self):
        projects.set_work(self.pid, check_cmd="")
        with mock.patch.object(worker, "_git_ready", return_value=("", "")), \
                mock.patch.object(worker, "_can_search", return_value=False):
            self.assertEqual(self._step(self._write("a.js")), "kept")
            self.assertEqual(projects.get(self.pid)["stuck"], 0)
            self.assertEqual(self._step(lambda ws: None, log=False), "nothing")
            self._step(lambda ws: None)
            self.assertEqual(projects.get(self.pid)["stuck"], 2)
            self._step(self._write("a.js", "longer"))
            self.assertEqual(projects.get(self.pid)["stuck"], 0)

    def test_at_the_stuck_limit_one_more_step_to_look_for_help(self):
        # none of the stuck steps searched or asked, and search is there: one more step, told plainly
        with mock.patch.object(config, "SELF_WORK_STUCK", 2), mock.patch.object(worker, "_can_search", return_value=True):
            projects.set_work(self.pid, steps_left=3)
            self._step(lambda ws: None, log=False)
            self._step(lambda ws: None, log=False)
            p = projects.get(self.pid)
            self.assertEqual(p["steps_left"], 1)                       # out of the steps it was given
            self.assertIn("one more step, told to search or ask first", projects.entries(self.pid)[-1]["text"])
            self.assertIn("This is the last step before the work stops", worker.prompt(p, self.ws))
            self._step(lambda ws: None, log=False)                     # it gets nowhere again: now it stops
            self.assertEqual(projects.get(self.pid)["steps_left"], 0)
            self.assertNotIn(self.pid, worker._last_chance)

    def test_never_past_the_steps_you_gave_it(self):
        with mock.patch.object(config, "SELF_WORK_STUCK", 2), mock.patch.object(worker, "_can_search", return_value=True):
            projects.set_work(self.pid, steps_left=2)
            self._step(lambda ws: None, log=False)
            self._step(lambda ws: None, log=False)
        self.assertEqual(projects.get(self.pid)["steps_left"], 0)

    def test_no_extra_step_when_it_already_looked(self):
        steps = [{"trace": [{"calls": [{"name": "web_search", "result": "1. MDN: requestAnimationFrame"}]}]}]
        with mock.patch.object(projects, "steps", return_value=steps):
            self.assertTrue(worker._reached_out(dict(projects.get(self.pid), stuck=2)))
        # a lookup that got nothing (refused by the popup, a page that wouldn't load, an ask switched off)
        for result in ("The user didn't allow that - nothing was sent.", "Couldn't read https://x: 404.",
                       "Asking a bigger model on your own is switched off. Work with what you have."):
            steps = [{"trace": [{"calls": [{"name": "read_page", "result": result}]}]}]
            with mock.patch.object(projects, "steps", return_value=steps):
                self.assertFalse(worker._reached_out(dict(projects.get(self.pid), stuck=2)), result)

    def test_a_work_step_isnt_a_stranger_s_turn(self):
        from core import assistant
        got = {}
        with mock.patch.object(assistant, "respond_to_job", lambda *a, **k: got.update(k) or ""):
            worker._respond("step prompt", projects.get(self.pid), self.ws)
        self.assertIs(got["outside"], False)

    def test_lookups_show_in_the_asks_view(self):
        from web import projects_web
        projects.add_step(self.pid, "kept", asks=[{"kind": "lookup", "tool": "web_search", "query": "nan accumulator",
                                                   "used": "", "ok": True, "at": "2026-12-23T02:00:00"}])
        found = [a for a in projects_web.history("asks")["asks"] if a.get("kind") == "lookup"]
        self.assertEqual((found[0]["query"], found[0]["project"]), ("nan accumulator", self.pid))
        step = projects_web.history(self.pid)["steps"][0]
        self.assertEqual(step["asks"][0]["kind"], "lookup")

    def test_a_lookup_isnt_matched_by_its_own_query_or_json_quoting(self):
        query = "requestAnimationFrame first frame timestamp undefined"
        calls = [{"name": "web_search", "arguments": json.dumps({"query": query}),
                  "result": "1. Why is requestAnimationFrame first frame timestamp undefined? - a forum"},
                 {"name": "read_page", "arguments": '{"url": "https://x.org"}',
                  "result": 'Start it with requestAnimationFrame(loop) and log("started here ok")'},
                 {"name": "edit_file", "arguments": json.dumps(
                     {"replace": 'requestAnimationFrame(loop) and log("started here ok")'}), "result": "ok"}]
        trace = [{"think": f"let me search for {query}", "calls": [calls[0]]},
                 {"think": "", "calls": [calls[1]]}, {"think": "", "calls": [calls[2]]}]
        out = worker._lookups(calls, trace)
        self.assertEqual(out[0]["used"], "")                 # the thought before it was the query, not use
        self.assertIn('log("started here ok")', out[1]["used"])   # quotes in the edit's JSON still match
        bad = worker._lookups([{"name": "read_page", "arguments": "{}", "result": "Couldn't read x: 404"}], [])
        self.assertFalse(bad[0]["ok"])

    def test_a_lookup_keeps_only_what_was_used(self):
        page = "Intro text nobody needs\nCall requestAnimationFrame(loop) to start the loop\nmore filler here\nfooter"
        calls = [{"name": "read_page", "arguments": '{"url": "https://example.org/raf"}', "result": page},
                 {"name": "edit_file", "arguments": '{"replace": "requestAnimationFrame(loop) to start the loop"}',
                  "result": "ok"},
                 {"name": "web_search", "arguments": '{"query": "nan accumulator"}', "result": "1. something else"}]
        out = worker._lookups(calls, [{"think": "", "calls": []}])
        self.assertEqual(out[0]["query"], "https://example.org/raf")
        self.assertIn("Call requestAnimationFrame(loop) to start the loop", out[0]["used"])
        self.assertNotIn("footer", out[0]["used"].replace("more filler here", ""))
        self.assertEqual((out[1]["query"], out[1]["used"]), ("nan accumulator", ""))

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

    def test_the_role_is_in_the_step_prompt(self):
        self._step(self._write("index.html"))
        self.assertNotIn("Your role", self.last_prompt)
        projects.set_work(self.pid, role="  a game designer\n who cares how jumps feel ")
        self.assertEqual(projects.get(self.pid)["role"], "a game designer who cares how jumps feel")
        self._step(self._write("a.js", "1"))
        self.assertIn("Your role on this project: a game designer who cares how jumps feel", self.last_prompt)
        self.assertLess(self.last_prompt.index("Goal:"), self.last_prompt.index("Your role"))
        projects.set_work(self.pid, role="x" * 2000)
        self.assertEqual(len(projects.get(self.pid)["role"]), projects.MAX_ROLE)

    def test_a_step_that_errors_is_still_judged(self):
        self._step(self._write("index.html", "<canvas>"))

        def broken(text, p, ws):
            with by_step(ws):
                os.remove(os.path.join(ws, "index.html"))   # got halfway, then the server gave up
            raise RuntimeError("llama.cpp error (HTTP 500): Failed to parse tool call arguments as JSON")
        self.assertEqual(worker.step(self.pid, respond=broken), "undone")
        self.assertTrue(os.path.exists(os.path.join(self.ws, "index.html")))
        texts = [e["text"] for e in projects.entries(self.pid)]
        self.assertTrue(any("stopped with an error" in t and "a part at a time" in t for t in texts))
        self.assertEqual(projects.get(self.pid)["stuck"], 1)

        def half(text, p, ws):
            with by_step(ws):
                self._write("level2.js")(ws)
            raise RuntimeError("connection reset")
        self.assertEqual(worker.step(self.pid, respond=half), "committed")     # passes: kept, but it counts
        self.assertEqual(projects.get(self.pid)["stuck"], 2)
        self.assertIn("step failed", self._git("log", "-1", "--format=%s"))

    def test_the_commit_says_what_was_tried_not_the_reply(self):
        def respond(text, p, ws):
            with by_step(ws):
                self._write("index.html")(ws)
            projects.log(p["id"], "tried", "added the canvas")
            return "*stretches lazily, tail flicking* Mew!", {"ran": True, "cut": False}
        worker.step(self.pid, respond=respond)
        self.assertIn("added the canvas", self._git("log", "-1", "--format=%s"))

    def test_done_in_a_step_that_was_undone_isnt_done(self):
        self._step(self._write("index.html"))
        self._step(lambda ws: os.remove(os.path.join(ws, "index.html")), done=True)
        p = projects.get(self.pid)
        self.assertEqual(p["status"], "active")
        self.assertIn("was undone", projects.entries(self.pid)[-1]["text"])

    def test_stopped_while_it_ran_doesnt_say_the_steps_ran_out(self):
        def respond(text, p, ws):
            with by_step(ws):
                self._write("index.html")(ws)
            projects.set_work(p["id"], steps_left=0)          # Stop pressed mid-step
            return "ok", {"ran": True, "cut": False}
        with mock.patch.object(worker, "_report") as said:
            worker.step(self.pid, respond=respond)
        said.assert_not_called()
        self.assertEqual(projects.get(self.pid)["steps_left"], 0)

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
            memory._project_work(f"/projects role {pid} a careful designer", ["/projects", "role", str(pid), "a", "careful", "designer"])
            self.assertEqual(projects.get(pid)["role"], "a careful designer")
            memory._project_work(f"/projects work {pid} 5", ["/projects", "work", str(pid), "5"])
            p = projects.get(pid)
            self.assertEqual((p["workspace"], p["check_cmd"], p["steps_left"]),
                             (os.path.realpath(self.ws), "npm test", 5))
            memory._project_work("/projects stop", ["/projects", "stop"])
            self.assertEqual(projects.get(pid)["steps_left"], 0)


class Page(_Temp):
    def post(self, **body):
        from web import projects_web

        code, _kind, out = projects_web.handle("POST", "/api", json.dumps(body).encode())
        return code, json.loads(out)

    def test_managed_from_the_page(self):
        from web import projects_web

        self.assertEqual(self.post(action="new", title="the site game")[0], 403)       # no key
        key = projects_web.KEY
        code, out = self.post(key=key, action="new", title="the site game", goal="three levels",
                              folder=self.ws, check="test -f index.html")
        self.assertTrue(out["ok"], out)
        p = projects.find("the site game")
        self.assertEqual((p["workspace"], p["check_cmd"]), (os.path.realpath(self.ws), "test -f index.html"))
        self.assertTrue(self.post(key=key, action="edit", id=p["id"], title="the site game", goal="three levels",
                                  role="a game designer", next="")[1]["ok"])
        self.assertEqual(projects_web.listing()["projects"][0]["role"], "a game designer")
        self.assertNotIn("a game designer", projects.render(projects.get(p["id"])))   # not in her chat prompt
        with mock.patch.object(worker, "_ensure_thread"):
            self.assertTrue(self.post(key=key, action="work", id=p["id"], steps=5)[1]["ok"])
        row = projects_web.listing()["projects"][0]
        self.assertEqual((row["working"], row["steps_left"], row["folder_shown"][:2]), (True, 5, "~/"))
        self.assertTrue(self.post(key=key, action="note", id=p["id"], kind="next", text="add level 2")[1]["ok"])
        self.assertEqual(projects.get(p["id"])["next"], "add level 2")
        entry = projects.entries(p["id"])[-1]["id"]
        self.assertTrue(self.post(key=key, action="wrong", entry=entry)[1]["ok"])
        self.assertTrue(self.post(key=key, action="stop", id=p["id"])[1]["ok"])
        self.assertEqual(projects.get(p["id"])["steps_left"], 0)
        self.assertFalse(self.post(key=key, action="folder", id=p["id"], folder=config.BASE_DIR)[1]["ok"])
        self.assertFalse(self.post(key=key, action="delete", id=p["id"])[1]["ok"])       # drop it first
        self.post(key=key, action="drop", id=p["id"])
        self.assertEqual(projects_web.listing()["dropped"][0]["id"], p["id"])
        self.assertTrue(self.post(key=key, action="delete", id=p["id"])[1]["ok"])
        self.assertFalse(self.post(key=key, action="edit", id=p["id"], title="x")[1]["ok"])

    def test_the_folder_picker(self):
        from web import projects_web

        os.makedirs(os.path.join(self.ws, "game", "assets"))
        os.makedirs(os.path.join(self.ws, ".hidden"))
        key = projects_web.KEY
        out = self.post(key=key, action="dirs", path=self.ws)[1]
        self.assertEqual((out["dirs"], out["usable"]), (["game"], True))
        self.assertTrue(out["path"].startswith("~/") and out["parent"])
        out = self.post(key=key, action="dirs", path=os.path.join(self.ws, "game", "gone", "deeper"))[1]
        self.assertEqual(out["dirs"], ["assets"])                 # not there yet: the nearest folder above
        out = self.post(key=key, action="dirs", path="~")[1]
        self.assertEqual((out["path"], out["parent"], out["usable"]), ("~", None, False))
        out = self.post(key=key, action="dirs", path=config.BASE_DIR)[1]
        self.assertFalse(out["usable"])           # her own folder, or (outside ~) refused and back at ~

    def test_recipes_tab(self):
        """Recipes moved here from the memory page (2026-12-19): the same add,
        edit, forget, restore and delete, through this page's own API."""
        from mind import skills
        from web import projects_web

        with mock.patch.object(skills, "DB_FILE", os.path.join(self.db, "skills.db")), \
                mock.patch.object(skills, "find_same", lambda name, when: None):
            key = projects_web.KEY
            self.assertEqual(self.post(action="rc_add", name="x", when="y", steps="a\nb")[0], 403)   # no key
            out = self.post(key=key, action="rc_add", name="check the voice server", when="is kokoro running",
                            steps="curl the health page\ntail the log")[1]
            self.assertTrue(out["ok"], out)
            r = projects_web.listing()["recipes"]["list"][0]
            self.assertEqual((r["name"], r["steps"], r["retired"]), ("check the voice server",
                                                                      ["curl the health page", "tail the log"], False))
            out = self.post(key=key, action="rc_edit", id=r["id"], name="check the voice server", when="is kokoro running", steps="only one")[1]
            self.assertFalse(out["ok"])
            self.assertIn("two steps", out["message"])
            self.assertFalse(self.post(key=key, action="rc_delete", id=r["id"])[1]["ok"])     # forget it first
            self.assertTrue(self.post(key=key, action="rc_forget", id=r["id"])[1]["ok"])
            self.assertTrue(projects_web.listing()["recipes"]["list"][0]["retired"])
            self.assertTrue(self.post(key=key, action="rc_delete", id=r["id"])[1]["ok"])
            self.assertEqual(projects_web.listing()["recipes"]["list"], [])

    def test_the_page_and_its_menu_entry(self):
        from web import chat_web, projects_web
        from ui import launcher

        _code, _kind, html = projects_web.handle("GET", "/", b"")
        self.assertIn(f'KEY = "{projects_web.KEY}"', html)
        with mock.patch("web.livefeed.url", return_value="http://127.0.0.1:8792"):
            labels = [e[0] for e in launcher.entries()]
            self.assertEqual(labels[labels.index("Live monitor") + 1], "Projects")      # first of her work and mind
            self.assertEqual(labels[-3:], ["Settings", "Connections", "Help"])          # setting her up, last
            with mock.patch.dict("web.livefeed.PAGES", {"chess": ("chess", None, lambda: True)}):
                labels = [e[0] for e in launcher.entries()]
            self.assertEqual(labels[-4:], ["Chess", "Settings", "Connections", "Help"])   # a plugin's page: with her work
            nav = chat_web._nav()
        row = next(n for n in nav if n[0] == "Projects")
        self.assertEqual((row[1], row[2]), ("/projects/", ""))       # a link, not a window


if __name__ == "__main__":
    unittest.main()


class LongGoals(_Temp):
    """A goal with a "Done when" list keeps its lines and isn't cut at a log entry's length."""
    GOAL = ("The platformer feels good to play. Done when:\n1. It runs the same on every monitor: the update "
            "runs at a fixed 60 steps a second using a time accumulator, and draws once per frame.\n\n\n\n"
            "2. Jumps are forgiving: a jump pressed up to 0.1s before landing still happens, and you can "
            "still jump 0.1s after running off a ledge.\n3. tests/pages.json has a page test that holds "
            "ArrowRight and expects player.x to grow, and it passes with the check.")

    def test_kept_whole_with_its_lines(self):
        pid, _ = projects.start("site", self.GOAL)
        goal = projects.get(pid)["goal"]
        self.assertGreater(len(goal), projects.MAX_ENTRY)
        self.assertTrue(goal.endswith("passes with the check."))
        self.assertIn("Done when:\n1. It runs", goal)
        self.assertNotIn("\n\n\n", goal)                     # runs of blank lines tidied
        projects.edit(pid, goal="a  b\n  c   ", next_step="first\nsecond")
        p = projects.get(pid)
        self.assertEqual((p["goal"], p["next"]), ("a b\nc", "first\nsecond"))
        projects.set_next(pid, "x" * 5000)
        self.assertEqual(len(projects.get(pid)["next"]), projects.MAX_NEXT)
