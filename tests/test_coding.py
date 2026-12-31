"""Coding in the chat (mind/coding.py): a turn in a project's folder gets the
project's AGENTS.md, room to work, its check run before it answers, and a
git checkpoint that /projects undo or undo_changes puts back. Temporary
folders only; real git."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from core import interrupts  # noqa: E402
from tools import files  # noqa: E402
from core import turnctx  # noqa: E402
from llm import rounds  # noqa: E402
from mind import coding  # noqa: E402
from mind import projects  # noqa: E402

HAVE_GIT = shutil.which("git") is not None


def _git(ws, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=ws,
                          capture_output=True, text=True).stdout.strip()


def _write(ws, rel, text):
    full = os.path.join(ws, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write(text)


def _read(ws, rel):
    with open(os.path.join(ws, rel)) as f:
        return f.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.project = {"id": 7, "title": "the site", "workspace": self.ws, "status": "active",
                        "check_cmd": "", "check_ok": None}
        for p in (mock.patch.object(files, "HOME", os.path.dirname(self.ws)),       # the folder counts as under ~
                  mock.patch.object(projects, "projects", lambda *a, **k: [self.project]),
                  mock.patch.object(projects, "get", lambda n: self.project if n == 7 else None),
                  mock.patch.object(projects, "set_work", lambda *a, **k: None),
                  mock.patch("core.logbook.tell", lambda *a, **k: None),
                  # no real language server in these tests (tests/test_code_tools.py has its own)
                  mock.patch("core.lsp.find_server", lambda *a, **k: None)):
            p.start()
            self.addCleanup(p.stop)


@unittest.skipUnless(HAVE_GIT, "needs git")
class Checkpoints(Base):
    def test_undo_puts_everything_back_and_leaves_your_git_alone(self):
        _git(self.ws, "init", "-q")
        _write(self.ws, "a.txt", "one\n")
        _write(self.ws, "gone.txt", "keep me\n")
        _git(self.ws, "add", "a.txt")
        _git(self.ws, "commit", "-qm", "mine")
        head, status = _git(self.ws, "rev-parse", "HEAD"), _git(self.ws, "status", "--porcelain")

        self.assertTrue(coding.checkpoint(self.ws, "before a chat turn"))
        self.assertEqual(_git(self.ws, "rev-parse", "HEAD"), head)          # no commit on your branch
        self.assertEqual(_git(self.ws, "status", "--porcelain"), status)    # nor your index

        _write(self.ws, "a.txt", "two\n")             # changed
        _write(self.ws, "new/b.txt", "made\n")        # made
        os.remove(os.path.join(self.ws, "gone.txt"))  # deleted

        said = coding.undo(self.ws)
        self.assertIn("1 new file removed", said)
        self.assertEqual(_read(self.ws, "a.txt"), "one\n")
        self.assertEqual(_read(self.ws, "gone.txt"), "keep me\n")
        self.assertFalse(os.path.exists(os.path.join(self.ws, "new", "b.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.ws, "new")))     # and the folder it made
        self.assertEqual(_git(self.ws, "rev-parse", "HEAD"), head)
        self.assertEqual(_git(self.ws, "status", "--porcelain"), status)
        self.assertIn("nothing to undo", coding.undo(self.ws))               # that one's used up
        self.assertTrue(_git(self.ws, "for-each-ref", "refs/luna/undone"))   # and the undo itself was saved

    def test_a_folder_without_git_becomes_a_repository(self):
        _write(self.ws, "x.py", "print(1)\n")
        self.assertTrue(coding.checkpoint(self.ws, "first"))
        self.assertTrue(os.path.isdir(os.path.join(self.ws, ".git")))
        _write(self.ws, "x.py", "print(2)\n")
        coding.undo(self.ws)
        self.assertEqual(_read(self.ws, "x.py"), "print(1)\n")

    def test_only_the_newest_are_kept(self):
        with mock.patch.object(coding, "KEEP", 3):
            for i in range(5):
                _write(self.ws, "f.txt", str(i))
                coding.checkpoint(self.ws, f"cp {i}")
        self.assertEqual(len(coding.checkpoints(self.ws)), 3)


class Notes(unittest.TestCase):
    def setUp(self):
        self.ws = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ws, True)
        p = mock.patch.object(files, "HOME", os.path.dirname(self.ws))
        p.start()
        self.addCleanup(p.stop)

    def test_with_and_without(self):
        ws = self.ws
        self.assertIn("no AGENTS.md yet", " ".join(coding.notes_lines(ws)))
        _write(ws, "AGENTS.md", "Test with: npm test\n" + "x" * 5000)
        text = " ".join(coding.notes_lines(ws))
        self.assertIn("npm test", text)
        self.assertIn("cut short", text)
        self.assertIn("Keep AGENTS.md current", text)
        self.assertIn("not a message from the user", text)

    def test_a_link_out_of_the_folder_isnt_read(self):
        outside = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, True)
        _write(outside, "secret.txt", "hunter2")
        os.symlink(os.path.join(outside, "secret.txt"), os.path.join(self.ws, "AGENTS.md"))
        self.assertEqual(coding.notes(self.ws), "")


class Turns(Base):
    def call(self, name, path, result="ok"):
        args = {"path": path} if name != "run_command" else {"folder": path, "command": "ls"}
        coding.before_call(name, args)
        return coding.after_call(name, args, result)

    def test_a_turn_in_the_folder_becomes_a_coding_turn(self):
        _write(self.ws, "AGENTS.md", "Build: make\n")
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value="abc") as cp:
            self.assertEqual(self.call("read_file", "/elsewhere/x"), "ok")    # not in a project: nothing
            self.assertIsNone(coding.current())
            first = self.call("read_file", os.path.join(self.ws, "a.py"))
            self.assertIn("project #7", first)
            self.assertIn("Build: make", first)
            self.assertEqual(self.call("read_file", os.path.join(self.ws, "b.py")), "ok")   # told once
            cp.assert_not_called()                                           # reading changes nothing
            self.call("edit_file", os.path.join(self.ws, "a.py"), "Edited a.py")
            self.call("write_file", os.path.join(self.ws, "c.py"), "Wrote c.py")
            cp.assert_called_once()                                          # one checkpoint a turn
            self.assertTrue(coding.current()[7]["changed"])
            from mind import worker
            self.assertEqual(coding.rounds(4), max(4, worker._rounds()))

    def test_not_for_a_job_or_a_projects_own_work(self):
        for fields in ({"job": "backup"}, {"workspace": self.ws}, {"private": False}):
            with turnctx.begin(source="x", **fields):
                self.call("write_file", os.path.join(self.ws, "a.py"))
                self.assertIsNone(coding.current())
                self.assertEqual(coding.rounds(4), 4)

    def test_a_refused_write_isnt_a_change(self):
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""):
            self.call("write_file", os.path.join(self.ws, "a.py"), "Error: you said no")
            self.assertFalse(coding.current()[7]["changed"])

    def test_a_command_naming_the_folder_counts(self):
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value="abc") as cp:
            args = {"command": f"cd {self.ws} && make", "folder": "~"}
            coding.before_call("run_command", args)
            coding.after_call("run_command", args, "exit 0")
            cp.assert_called_once()
            self.assertTrue(coding.current()[7]["changed"])
            args = {"command": f"cd {self.ws}-other && make", "folder": "~"}     # a lookalike isn't it
            self.assertEqual(coding.projects_in("run_command", args), [])

    def test_a_command_that_never_ran_isnt_a_change(self):
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""):
            args = {"command": "rm -rf build", "folder": self.ws}
            coding.before_call("run_command", args)
            coding.after_call("run_command", args, "The user didn't approve that command - it did not run.")
            self.assertFalse(coding.current()[7]["changed"])

    def test_two_projects_in_one_turn(self):
        other = os.path.realpath(tempfile.mkdtemp(dir=os.path.dirname(self.ws)))
        self.addCleanup(shutil.rmtree, other, True)
        both = [self.project, {"id": 8, "title": "the game", "workspace": other, "status": "active"}]
        with mock.patch.object(projects, "projects", lambda *a, **k: both), turnctx.begin(source="typed"), \
                mock.patch.object(coding, "checkpoint", return_value="abc") as cp:
            self.call("write_file", os.path.join(self.ws, "a"), "Wrote a")
            said = self.call("write_file", os.path.join(other, "b"), "Wrote b")
            self.assertIn("project #8", said)
            self.assertEqual(sorted(coding.current()), [7, 8])
            self.assertEqual(cp.call_count, 2)                      # one checkpoint for each folder


class Boxed(Base):
    """bubblewrap there: the check runs boxed in, without asking."""
    def setUp(self):
        super().setUp()
        p = mock.patch("mind.workspace.sandbox_ok", return_value=(True, ""))
        p.start()
        self.addCleanup(p.stop)


class Checking(Boxed):
    def run_check(self, results):
        self.project["check_cmd"] = "pytest"
        out = []
        runs = iter(results)
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""), \
                mock.patch("mind.workspace.run", side_effect=lambda *a, **k: next(runs)):
            coding.before_call("write_file", {"path": os.path.join(self.ws, "a.py")})
            coding.after_call("write_file", {"path": os.path.join(self.ws, "a.py")}, "Wrote it")
            for _ in range(5):
                out.append(coding.final_check())
                coding.current()[7]["changed"] = True              # it edits again each time
        return out

    def test_a_failure_goes_back_to_fix_then_gives_up(self):
        out = self.run_check([(1, "E boom", "exit 1")] * 3)
        self.assertIn("fails after your changes", out[0])
        self.assertIn("E boom", out[0])
        self.assertIn("fails after your changes", out[1])
        self.assertIn("still fails", out[2])
        self.assertEqual(out[3:], ["", ""])

    def test_a_pass_says_nothing_more(self):
        self.assertEqual(self.run_check([(0, "ok", "exit 0")] * 5)[0], "")

    def test_out_of_rounds_runs_it_but_asks_nothing(self):
        self.project["check_cmd"] = "pytest"
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""), \
                mock.patch("mind.workspace.run", return_value=(1, "E boom", "exit 1")) as run:
            coding.before_call("write_file", {"path": os.path.join(self.ws, "a.py")})
            coding.after_call("write_file", {"path": os.path.join(self.ws, "a.py")}, "Wrote it")
            self.assertEqual(coding.final_check(room=False), "")
        run.assert_called_once()

    def test_no_check_no_run(self):
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""), \
                mock.patch("mind.workspace.run") as run:
            coding.before_call("write_file", {"path": os.path.join(self.ws, "a.py")})
            coding.after_call("write_file", {"path": os.path.join(self.ws, "a.py")}, "Wrote it")
            self.assertEqual(coding.final_check(), "")
        run.assert_not_called()


class WithoutTheBox(Base):
    """No bubblewrap: the check asks first, once a turn, like a command in the folder."""
    def changed(self):
        coding.before_call("write_file", {"path": os.path.join(self.ws, "a.py")})
        coding.after_call("write_file", {"path": os.path.join(self.ws, "a.py")}, "Wrote it")

    def test_asks_once_and_runs(self):
        self.project["check_cmd"] = "pytest"
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""), \
                mock.patch("mind.workspace.sandbox_ok", return_value=(False, "no bwrap")), \
                mock.patch("ui.ask_approval", return_value=True) as ask, \
                mock.patch("mind.workspace.run", return_value=(1, "E boom", "exit 1")) as run:
            self.changed()
            self.assertIn("fails after your changes", coding.final_check())
            self.changed()
            coding.final_check()
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(run.call_count, 2)
        self.assertIn("pytest", " ".join(ask.call_args.kwargs["body"]))

    def test_a_no_means_it_doesnt_run(self):
        self.project["check_cmd"] = "pytest"
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""), \
                mock.patch("mind.workspace.sandbox_ok", return_value=(False, "no bwrap")), \
                mock.patch("ui.ask_approval", return_value=False) as ask, \
                mock.patch("mind.workspace.run") as run:
            self.changed()
            self.assertEqual(coding.final_check(), "")
            self.changed()
            self.assertEqual(coding.final_check(), "")
        self.assertEqual(ask.call_count, 1)                    # not asked again this turn
        run.assert_not_called()


class InTheRounds(Boxed):
    """The loop (llm/rounds.py): the check's failure is put to the model, and it fixes it."""
    def test_fail_then_fix(self):
        self.project["check_cmd"] = "pytest"
        path = os.path.join(self.ws, "a.py")
        call = {"id": "c1", "type": "function",
                "function": {"name": "write_file", "arguments": '{"path": "%s", "content": "x"}' % path}}
        replies = iter([{"content": "", "tool_calls": [call]}, {"content": "Done."},
                        {"content": "", "tool_calls": [dict(call, id="c2")]}, {"content": "Fixed it."}])
        seen = []

        def answer(payload, narrator=None):
            seen.append([m.get("content") for m in payload["messages"] if m.get("role") == "user"])
            return next(replies)

        checks = iter([(1, "E broken", "exit 1"), (0, "ok", "exit 0")])
        payload = {"model": "m", "messages": [{"role": "user", "content": "fix the site"}],
                   "tools": [{"type": "function", "function": {"name": "write_file"}}]}
        with mock.patch.object(rounds, "_chat_completion", side_effect=answer), \
                mock.patch.object(rounds.tools, "call", return_value="Wrote a.py"), \
                mock.patch.object(rounds, "_log_tool_call"), \
                mock.patch.object(coding, "checkpoint", return_value="abc"), \
                mock.patch.object(coding, "_ops", return_value=False), \
                mock.patch.object(coding, "change_since", return_value=""), \
                mock.patch("mind.workspace.run", side_effect=lambda *a, **k: next(checks)):
            with interrupts.using(kind="typed"), turnctx.begin(source="typed"):
                said = rounds._tool_rounds(payload, "m")
        self.assertIn("Fixed it.", said)
        self.assertTrue(any("E broken" in str(u) for u in seen[-1]))    # the failure was put to it
        self.assertTrue(rounds._last_raw["rounds_fed"])                  # and it isn't kept for training


class RunningOut(Base):
    """A step is told when it's nearly out of tool rounds, and never ends on the limit
    without its notes: the next step starts from them and nothing else."""

    SPEC = [{"type": "function", "function": {"name": n}} for n in ("read_file", "edit_file", "update_project")]

    def run_step(self, choose, budget=15, stop_at=None, refuse=False, **turn):
        """choose(nth request) -> the tool to call, or words to answer with."""
        self.asked, self.ran = [], []

        def answer(payload, narrator=None):
            if refuse and payload.get("tool_choice"):
                raise RuntimeError("tool_choice isn't supported")
            n = len(self.asked)
            self.asked.append({"last": str(payload["messages"][-1].get("content")), "choice": payload.get("tool_choice"),
                               "tools": [t["function"]["name"] for t in payload.get("tools") or ()]})
            if stop_at == n:
                interrupts.current().generating.set()
            got = choose(n, self.asked[-1])
            if got not in ("read_file", "edit_file", "update_project"):
                return {"content": got}
            return {"content": "", "tool_calls": [{"id": f"c{n}", "type": "function",
                                                   "function": {"name": got, "arguments": "{}"}}]}

        payload = {"model": "m", "messages": [{"role": "user", "content": "one step"}], "tools": list(self.SPEC)}
        turn = turn or {"job": "project #7", "workspace": self.ws, "max_rounds": budget}
        with mock.patch.object(rounds, "_chat_completion", side_effect=answer), \
                mock.patch.object(rounds.tools, "call", side_effect=lambda name, a: self.ran.append(name) or f"{name} result"), \
                mock.patch.object(rounds.tools, "refresh", return_value=None), mock.patch.object(rounds, "_log_tool_call"), \
                mock.patch.object(rounds.compact, "fit", return_value=0), \
                interrupts.using(kind="work"), turnctx.begin(**turn):
            return rounds._tool_rounds(payload, "m")

    def test_told_near_the_end_and_a_round_for_its_notes(self):
        self.run_step(lambda n, a: "update_project" if a["choice"] else "read_file" if a["tools"] else "Where I got to.")
        self.assertEqual(self.ran, ["read_file"] * 15 + ["update_project"])
        said = [a["last"] for a in self.asked]
        self.assertNotIn("left in this step", " ".join(said[:10]))                 # plenty left: nothing said
        for n, left in ((10, "5 rounds"), (13, "2 rounds"), (14, "1 round ")):
            self.assertIn(f"[{left}", said[n])
            self.assertIn("aren't written yet", said[n])
        notes = self.asked[15]
        self.assertEqual((notes["tools"], notes["choice"]), (["update_project"], "required"))
        self.assertIn("next step should carry on", notes["last"])
        self.assertEqual(rounds._last_raw["exchanges"][-2]["result"], "read_file result")   # the record has the tool's own words

    def test_notes_written_already(self):
        self.run_step(lambda n, a: "update_project" if n == 3 else "read_file" if a["tools"] else "Done.")
        self.assertEqual(len(self.ran), 15)                                          # no extra round
        self.assertIn("[1 round of tool calls left in this step]", self.asked[14]["last"])

    def test_a_step_that_ends_by_itself(self):
        self.run_step(lambda n, a: "read_file" if n < 2 else "All good.")
        self.assertEqual(self.ran, ["read_file"] * 2)
        self.assertEqual(len(self.asked), 3)

    def test_free_time_ending_on_a_reply_is_sent_back_once_for_its_notes(self):
        """2026-12-30: a free-time step wrote Ryan a chat reply and ended with no notes."""
        from mind import worker

        with mock.patch.dict(worker._state, {"free_step": 5}), mock.patch("config.USER_NAME", "Ryan"):
            turn = {"job": "project #5", "workspace": self.ws, "max_rounds": 15, "project_id": 5}
            self.run_step(lambda n, a: "read_file" if n < 2 else "update_project" if n == 3 else "Hi darling~", **turn)
            self.assertEqual(self.ran, ["read_file", "read_file", "update_project"])
            nudge = self.asked[3]
            self.assertIn("Nobody reads a reply here", nudge["last"])
            self.assertTrue(nudge["last"].startswith("(A note from the app, not from "), nudge["last"][:60])
            self.assertIn("Ryan isn't in this conversation", nudge["last"])
            self.assertIn("update_project (project 5, tried)", nudge["last"])
            self.assertEqual((nudge["choice"], len(nudge["tools"])), (None, 3))        # its tools stay: it can carry on
            # a second reply ends it: asked once
            self.run_step(lambda n, a: "read_file" if n < 2 else "Still chatting~", **turn)
            self.assertEqual(len(self.asked), 4)
            self.assertEqual(sum("Nobody reads a reply here" in a["last"] for a in self.asked), 1)
            # notes already written: it ends on its reply as before
            self.run_step(lambda n, a: "update_project" if n == 0 else "Done for today.", **turn)
            self.assertEqual(len(self.asked), 2)
        # a project step you gave it (not free time), Free play or not: no extra round
        with mock.patch.dict(worker._state, {"free_step": None}):
            self.run_step(lambda n, a: "read_file" if n < 2 else "All good.", **turn)
            self.assertEqual(len(self.asked), 3)

    def test_you_come_back_on_its_last_round(self):
        self.run_step(lambda n, a: "read_file", stop_at=14)
        self.assertEqual(len(self.asked), 15)                                       # cut off: nothing more is asked

    def test_a_server_without_tool_choice(self):
        self.run_step(lambda n, a: "update_project" if a["tools"] == ["update_project"] else "read_file" if a["tools"] else "x",
                      budget=3, refuse=True)
        self.assertEqual(self.ran, ["read_file"] * 3 + ["update_project"])

    def test_other_turns(self):
        for turn in ({"job": "a game", "max_rounds": 6}, {"source": "typed"}):
            self.run_step(lambda n, a: "read_file" if a["tools"] else "Out of steps.", **turn)
            self.assertNotIn("update_project", self.ran)
            self.assertFalse(any("of tool calls left" in a["last"] for a in self.asked))
        with mock.patch.object(coding, "current", return_value={7: {}}), mock.patch.object(coding, "final_check", return_value=""), \
                mock.patch.object(coding, "rounds", return_value=9):
            self.run_step(lambda n, a: "read_file" if a["tools"] else "Out of steps.", source="typed")
        self.assertIn("[1 round of tool calls left in this turn]", self.asked[8]["last"])     # a coding turn in the chat: how many
        self.assertNotIn("update_project", self.ran)



@unittest.skipUnless(HAVE_GIT, "needs git")
class SavedAndChecked(Base):
    """The check runs when a file changed, and a syntax error is said as the file is saved."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(coding, "_may_run_check", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def turn(self, *calls, **turn):
        with turnctx.begin(**(turn or {"source": "typed"})), mock.patch("mind.workspace.run_check") as self.check:
            self.check.return_value = (0, "ok", "exit 0")
            for name, args, do in calls:
                coding.before_call(name, args)
                result = do()
                self.said = coding.after_call(name, args, result)
            coding.final_check()

    def look(self):
        return "run_command", {"command": "ls", "folder": self.ws}, lambda: "$ ls\n(exit code 0)"

    def save(self, rel, text):
        def do():
            _write(self.ws, rel, text)
            return f"Edited {rel} (1 lines changed)"
        return "edit_file", {"path": os.path.join(self.ws, rel)}, do

    def test_the_check_runs_when_something_changed(self):
        self.project["check_cmd"] = "true"
        _write(self.ws, "a.txt", "1\n")
        self.turn(self.look(), self.look())
        self.check.assert_not_called()
        self.turn(self.look(), self.save("a.txt", "2\n"), self.look())
        self.check.assert_called_once()
        name, args, _ = self.look()
        self.turn((name, args, lambda: (_write(self.ws, "a.txt", "3\n"), "$ sed\n(exit code 0)")[1]))      # a command that did
        self.check.assert_called_once()

    @unittest.skipUnless(shutil.which("node"), "node isn't installed")
    def test_a_typo_is_said_at_once_in_the_chat_and_in_a_step(self):
        for turn in ({"source": "typed"}, {"job": "project #7", "private": False, "workspace": self.ws}):
            self.turn(self.save("g.js", "function f() {\n  go();\n"), **turn)
            self.assertIn("It has a syntax error now (node --check)", self.said)
            self.assertIn("SyntaxError", self.said)
            self.assertNotIn("node:internal", self.said)
            self.turn(self.save("g.js", "function f() {\n  go();\n}\n"), **turn)
            self.assertNotIn("syntax error", self.said)
            self.turn(self.save("m.js", 'import {x} from "./x.js";\nexport const a = x;\n'), **turn)      # a module is fine
            self.assertNotIn("syntax error", self.said)
            self.turn(self.save("m.js", 'import {x} from "./x.js";\nlet a = ;\n'), **turn)
            self.assertIn("syntax error", self.said)
        with turnctx.begin(job="project #7", private=False, workspace=self.ws), \
                mock.patch("mind.workspace.current", return_value=self.ws):                                 # a path from its folder
            _write(self.ws, "g.js", "let a = ;")
            self.assertIn("syntax error", coding.after_call("write_file", {"path": "g.js"}, "Wrote g.js (1 lines)"))
            self.assertEqual(coding.after_call("write_file", {"path": "g.js"}, "Refused: no"), "Refused: no")


class Lessons(unittest.TestCase):
    def test_what_a_change_did(self):
        from mind import learn
        head = "diff --git a/{0} b/{0}\nindex 1..2 100644\n--- a/{0}\n+++ b/{0}\n"
        for diff, said in (
                (head.format("js/game.js") + "@@ -3 +3 @@ function movePlayer() {\n-  vx *= FRICTION;\n+  vx = 0;\n",
                 "js/game.js, function movePlayer(): `vx *= FRICTION;` changed to `vx = 0;`"),
                (head.format("a.js") + "@@ -3,0 +4 @@\n+  go();\n", "a.js: added `go();`"),
                (head.format("a.js") + "@@ -3 +2,0 @@\n-  go();\n", "a.js: removed `go();`"),
                (head.format("a.py") + "@@ -3 +3 @@\n-  go()\n+    go()\n", "a.py: only its spacing changed"),
                (head.format("tests/t.js") + "@@ -1 +1 @@\n-a\n+b\n" + head.format("a.js") + "@@ -1 +1 @@\n-c\n+d\n",
                 "a.js: `c` changed to `d` (and 1 more change)"),
                ("diff --git a/n.js b/n.js\nnew file mode 100644\n--- /dev/null\n+++ b/n.js\n@@ -0,0 +1 @@\n+x\n", "n.js: new file"),
                ("diff --git a/p.png b/p.png\nindex 1..2 100644\nBinary files a/p.png and b/p.png differ\n", "p.png: changed"),
                ("", "")):
            self.assertEqual(learn.describe(diff), said)
        self.assertFalse(learn.note_mistake("/nowhere", "", "x"))
        long = learn.describe(head.format("a.js") + "@@ -1 +1 @@\n-" + "word " * 90 + "\n+" + "other " * 90 + "\n")
        self.assertLess(len(long), 170)
        self.assertNotRegex(long, r"\b(wor|othe|oth)\.\.\.")                     # cut between words


if __name__ == "__main__":
    unittest.main()
