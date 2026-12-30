"""Nobody's work is lost: a write over a file the model hasn't seen all of is refused (tools/unseen.py),
and an undo takes back what the agent changed and nothing else (mind/changes.py). Real git, temporary
folders."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401
from tests.by_step import by_step  # noqa: E402

from core import interrupts, turnctx  # noqa: E402
from llm import rounds  # noqa: E402
from mind import changes, coding, projects, worker  # noqa: E402
import tools  # noqa: E402
from tools import files  # noqa: E402
from tests.test_coding import Base, _git, _read, _write  # noqa: E402
from tests.test_project_work import _Temp  # noqa: E402

BIG = "".join(f"function f{i}() {{ return {i}; }}\n" for i in range(900))
GIT = shutil.which("git") is not None


def called(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "x", "function": {"name": name, "arguments": json.dumps(args)}}]}


def gave(text):
    return {"role": "tool", "content": text}


class Unseen(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(files, "_ask", return_value=True)
        p.start()
        self.addCleanup(p.stop)
        self.path = os.path.join(self.ws, "game.js")
        _write(self.ws, "game.js", BIG)
        self.said = []                       # the prompt

    def read(self, part="", path=None):
        with turnctx.begin(source="typed"):
            out = files._read_file(path or self.path, part)
        self.said += [called("read_file", path=path or self.path, part=part), gave(out)]
        return out

    def write(self, text, path=None, **turn):
        with turnctx.begin(source="typed", prompt=self.said, **turn):
            return tools.call("write_file", json.dumps({"path": path or self.path, "content": text}))

    def test_read_in_part_written_whole(self):
        part = self.read().split("... [lines")[0]
        out = self.write(part.replace("return 1;", "return 42;"))
        self.assertTrue(out.startswith("Not written: this would delete"), out)
        shown = part.count("\n")
        self.assertIn(f"{shown + 1}-900", out)
        self.assertEqual(_read(self.ws, "game.js"), BIG)
        # the rest read too: now it knows what it leaves out, and may
        at = shown + 1
        while at <= 900:
            at = 1 + int(self.read(f"{at}-900").split("lines ")[1].split(" of")[0].split("-")[1])
        out = self.write("start();\n")
        self.assertIn("(1 lines, was 900)", out)

    def test_what_was_cut_to_make_room_isnt_in_front_of_it(self):
        _write(self.ws, "game.js", BIG[:4000])
        self.read()
        self.said[-1] = gave(self.said[-1]["content"][:300] + "\n[... cut to make room in the prompt: 4000 characters in all.]")
        self.assertIn("Not written", self.write("start();\n"))

    def test_nothing_in_the_way_of_ordinary_writes(self):
        _write(self.ws, "game.js", "let a = 1;\nlet speed = 5;\nrun();\n")
        self.assertIn("Replaced", self.write("let a = 1;\nlet speed = 5;\nrun();\nmore();\n"))          # only adds: never read it
        self.read()
        self.assertIn("Replaced", self.write("run();\n"))                                                 # read, and shortened
        self.assertIn("Wrote", self.write("x", path=os.path.join(self.ws, "new.js")))
        # its own edit, in the middle of a line, isn't something it hasn't seen
        _write(self.ws, "game.js", "const RUN = 0.35 * speed;\nrun();\n")
        self.said = [called("edit_file", path=self.path, find="0.25 * speed", replace="0.35 * speed"), gave("Edited"), gave("run();")]
        self.assertIn("Replaced", self.write("go();\n"))

    def test_seen_some_other_way(self):
        _write(self.ws, "game.js", "one();\n  two();\n")
        for how in (gave("$ cat game.js\none();\n  two();\n(exit code 0)"), {"role": "user", "content": "here it is:\none();\n  two();"},
                    gave("     1|one();\n     2|  two();"), gave("~/site/game.js:1: one();\n~/site/game.js:2: two();"),
                    called("write_file", path=self.path, content="one();\n  two();\n"),
                    {"role": "user", "content": [{"type": "text", "text": "one();\n  two();"}]}):
            _write(self.ws, "game.js", "one();\n  two();\n")
            self.said = [how]
            self.assertIn("Replaced", self.write("three();\n"), how)

    def test_a_line_too_long_to_show(self):
        _write(self.ws, "game.js", "x" * 40000 + "\nend();\n")
        self.read("1")
        self.read("2")
        out = self.write("new\n", workspace=self.ws)                 # background work: nobody there to ask
        self.assertIn("line 1 of", out)
        self.assertIn("too long to be shown", out)                   # and not "read it first", for ever
        self.assertNotIn("read those lines", out)
        self.assertTrue(_read(self.ws, "game.js").startswith("xxx"))
        self.assertIn("Replaced", self.write("new\n"))               # you're there: asked, and told what it hasn't seen
        call = files._ask.call_args
        self.assertIn("only seen the first 12,000 of 40,000", call.args[2][0])
        self.assertTrue(call.kwargs["always"])                       # "yes to all" doesn't cover it

    def test_other_lines_it_never_read_still_have_to_be(self):
        _write(self.ws, "game.js", "x" * 40000 + "\nend();\n")
        self.read("1")
        self.assertIn("read those lines", self.write("new\n"))

    def test_line_numbers_copied_along(self):
        _write(self.ws, "game.js", "one();\ntwo();\n")
        self.read("1-2")
        self.write("     1|one();\n     2|two();\n     3|three();\n")
        self.assertEqual(_read(self.ws, "game.js"), "one();\ntwo();\nthree();\n")
        with turnctx.begin(source="typed"):
            files._edit_file(self.path, "two();", "     2|two();\n     3|more();")
            self.assertEqual(_read(self.ws, "game.js"), "one();\ntwo();\nmore();\nthree();\n")
            files._edit_file(self.path, "one();", "1|one")                                    # a line like that is a line like that
            self.assertIn("1|one\n", _read(self.ws, "game.js"))
            _write(self.ws, "game.js", "1|a\n2|b\n")
            files._write_file(self.path, "1|a\n2|c\n")
        self.assertEqual(_read(self.ws, "game.js"), "1|a\n2|c\n")

    def test_where_it_holds(self):
        never = [{"role": "user", "content": "hi"}]
        self.said = list(never)
        self.assertIn("Not written", self.write("x\n"))                                 # a project's folder: even never read
        elsewhere = tempfile.mkdtemp(dir=os.path.dirname(self.ws))
        self.addCleanup(shutil.rmtree, elsewhere, True)
        report = os.path.join(elsewhere, "report.md")
        _write(elsewhere, "report.md", "yesterday\n")
        self.assertIn("Replaced", self.write("today\n", path=report))                  # a job's report over the last one
        _write(elsewhere, "report.md", BIG)
        self.read("1-20", path=report)
        self.assertIn("Not written", self.write("today\n", path=report))               # but not one it's read a part of
        with turnctx.begin(source="typed"):
            self.assertIn("Replaced", files._write_file(self.path, "x\n"))              # no prompt to hold it against

    def test_the_note_is_never_saved_as_the_text(self):
        note = "<left out to make room: 24100 characters>"
        for name, args in (("write_file", {"path": self.path, "content": note}),
                           ("write_file", {"path": self.path, "content": f"a();\n{note}\n"}),
                           ("edit_file", {"path": self.path, "find": "function f1()", "replace": note})):
            with turnctx.begin(source="typed", prompt=[]):
                self.assertIn("Nothing was done", tools.call(name, json.dumps(args)))
        self.assertEqual(_read(self.ws, "game.js"), BIG)
        _write(self.ws, "game.js", f"a();\n{note}\n")                                   # one that got in before: can come out
        with turnctx.begin(source="typed", prompt=[]):
            self.assertIn("Edited", tools.call("edit_file", json.dumps({"path": self.path, "find": note, "replace": "b();"})))


@unittest.skipUnless(GIT, "needs git")
class ChatUndo(Base):
    def setUp(self):
        super().setUp()
        _write(self.ws, "game.js", "a\nb\nc\nd\ne\nf\ng\nh\n")
        _write(self.ws, "mine.txt", "mine\n")

    def turn(self, *calls):
        """One chat turn: (tool, what it does to the folder)."""
        with turnctx.begin(source="typed"):
            for name, do in calls:
                args = {"command": "x", "folder": self.ws} if name == "run_command" else {"path": os.path.join(self.ws, "game.js")}
                coding.before_call(name, args)
                do()
                coding.after_call(name, args, "Edited x" if name != "run_command" else "$ x\n(exit code 0)")

    def edit(self, a, b):
        return "edit_file", lambda: _write(self.ws, "game.js", _read(self.ws, "game.js").replace(a, b))

    LOOK = ("run_command", lambda: None)

    def test_a_turn_that_only_looked_isnt_what_gets_undone(self):
        self.turn(self.edit("b\n", "BAD\n"))
        self.turn(self.LOOK, self.LOOK)
        self.assertEqual(len(coding.checkpoints(self.ws)), 1)
        _write(self.ws, "mine.txt", "mine, and more\n")              # you, in an editor
        said = coding.undo(self.ws)
        self.assertIn("1 file.", said)
        self.assertEqual(_read(self.ws, "game.js"), "a\nb\nc\nd\ne\nf\ng\nh\n")
        self.assertEqual(_read(self.ws, "mine.txt"), "mine, and more\n")
        self.assertIn("nothing to undo", coding.undo(self.ws))

    def test_looking_first_then_changing(self):
        self.turn(self.LOOK, self.edit("b\n", "B\n"), self.LOOK, self.edit("c\n", "C\n"))
        self.turn(self.edit("d\n", "D\n"))
        coding.undo(self.ws)
        self.assertEqual(_read(self.ws, "game.js"), "a\nB\nC\nd\ne\nf\ng\nh\n")
        coding.undo(self.ws)
        self.assertEqual(_read(self.ws, "game.js"), "a\nb\nc\nd\ne\nf\ng\nh\n")

    def test_your_changes_in_the_same_file_stay(self):
        self.turn(self.edit("b\n", "BAD\n"))
        _write(self.ws, "game.js", _read(self.ws, "game.js").replace("g\n", "g, yours\n"))
        coding.undo(self.ws)
        self.assertEqual(_read(self.ws, "game.js"), "a\nb\nc\nd\ne\nf\ng, yours\nh\n")
        self.turn(self.edit("b\n", "BAD\n"))
        _write(self.ws, "game.js", _read(self.ws, "game.js").replace("BAD\n", "BAD, but you fixed it\n"))
        said = coding.undo(self.ws)                                   # the very same line: left, and said
        self.assertIn("Left as they are", said)
        self.assertIn("game.js", said)
        self.assertIn("you fixed it", _read(self.ws, "game.js"))

    def test_made_deleted_and_changed_by_you_in_the_middle_of_a_turn(self):
        def made():
            _write(self.ws, "new/x y.js", "new\n")
            os.remove(os.path.join(self.ws, "mine.txt"))
        self.turn(("run_command", made), ("run_command", lambda: None))
        _write(self.ws, "yours.txt", "yours\n")
        said = coding.undo(self.ws)
        self.assertIn("2 files (1 new file removed)", said)
        self.assertFalse(os.path.exists(os.path.join(self.ws, "new")))
        self.assertEqual(_read(self.ws, "mine.txt"), "mine\n")
        self.assertEqual(_read(self.ws, "yours.txt"), "yours\n")
        # between two of its calls
        self.turn(self.edit("b\n", "B\n"), ("read_file", lambda: _write(self.ws, "mine.txt", "typed meanwhile\n")), self.edit("c\n", "C\n"))
        coding.undo(self.ws)
        self.assertEqual(_read(self.ws, "game.js"), "a\nb\nc\nd\ne\nf\ng\nh\n")
        self.assertEqual(_read(self.ws, "mine.txt"), "typed meanwhile\n")

    def test_a_turn_that_put_its_own_change_back(self):
        self.turn(self.edit("b\n", "BAD\n"))
        self.turn(self.edit("c\n", "C\n"), self.edit("C\n", "c\n"))
        self.assertEqual(len(coding.checkpoints(self.ws)), 1)
        coding.undo(self.ws)
        self.assertEqual(_read(self.ws, "game.js"), "a\nb\nc\nd\ne\nf\ng\nh\n")

    def test_undone_in_the_middle_of_a_turn(self):
        self.turn(self.edit("b\n", "BAD\n"), ("read_file", lambda: coding.undo(self.ws)), self.edit("c\n", "C\n"))
        self.assertEqual(_read(self.ws, "game.js"), "a\nb\nC\nd\ne\nf\ng\nh\n")
        coding.undo(self.ws)                                          # what came after it can be undone too
        self.assertEqual(_read(self.ws, "game.js"), "a\nb\nc\nd\ne\nf\ng\nh\n")

    def test_a_snapshot_starts_from_the_last_one(self):
        """In a folder with nothing committed every file was read again for each one."""
        gitdir = coding._repo(self.ws)
        first = changes.tree(self.ws, gitdir)
        kept = os.path.join(gitdir, "luna-snapshot-index")
        self.assertTrue(os.path.isfile(kept))
        self.assertEqual(changes.tree(self.ws, gitdir), first)
        for n in range(20):                                           # the same size, straight after: still seen
            _write(self.ws, "game.js", f"{n:03}\n")
            now = changes.tree(self.ws, gitdir)
            self.assertNotEqual(now, first)
            first = now

    def test_a_checkpoint_from_before_this(self):
        coding.checkpoint(self.ws, "before a chat turn on project #7")
        _write(self.ws, "game.js", "BAD\n")
        coding.checkpoint(self.ws, "before a chat turn on project #7")         # a turn that only looked
        self.assertIn("Put the files back", coding.undo(self.ws))
        self.assertEqual(_read(self.ws, "game.js"), "a\nb\nc\nd\ne\nf\ng\nh\n")

    def test_your_branch_and_index_are_left_alone(self):
        _git(self.ws, "init", "-q")
        _git(self.ws, "add", "game.js")
        _git(self.ws, "commit", "-qm", "mine")
        head, status = _git(self.ws, "rev-parse", "HEAD"), _git(self.ws, "status", "--porcelain")
        self.turn(self.edit("b\n", "B\n"), self.LOOK)
        coding.undo(self.ws)
        self.assertEqual((_git(self.ws, "rev-parse", "HEAD"), _git(self.ws, "status", "--porcelain")), (head, status))
        self.assertEqual([n for n in os.listdir(os.path.join(self.ws, ".git")) if n.startswith("luna-")], ["luna-snapshot-index"])

    def test_bytes_and_modes_come_back_as_they_were(self):
        raw = bytes(range(256)) * 40
        path = os.path.join(self.ws, "p.png")
        with open(path, "wb") as f:
            f.write(raw)
        os.chmod(path, 0o755)

        def spoil():
            with open(path, "wb") as f:
                f.write(b"\x00short")
            os.chmod(path, 0o644)
        self.turn(("run_command", spoil))
        coding.undo(self.ws)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), raw)
        self.assertTrue(os.stat(path).st_mode & 0o100)


@unittest.skipUnless(GIT, "needs git")
class StepUndo(_Temp):
    def setUp(self):
        super().setUp()
        self.pid, _ = projects.start("the game", "a game")
        _write(self.ws, "a.txt", "ok\n1\n2\n3\n4\n5\n6\n7\n")
        _write(self.ws, "mine.txt", "v1\n")
        projects.set_work(self.pid, workspace=self.ws, check_cmd="head -1 a.txt | grep -q ok", steps_left=20)
        self.step(lambda: None)

    def step(self, change, meanwhile=lambda: None, check=None):
        def respond(text, p, ws):
            self.prompt = text
            with by_step(ws):
                change()
            meanwhile()
            projects.log(p["id"], "tried", "a step")
            return "a step", {"ran": True, "cut": False}
        real = worker._check

        def during(p, ws):
            if check:
                check()
            return real(p, ws)
        with mock.patch.object(worker, "_check", during), mock.patch.object(worker, "_report") as self.report:
            return worker.step(self.pid, respond=respond)

    def swap(self, a, b):
        _write(self.ws, "a.txt", _read(self.ws, "a.txt").replace(a, b))

    def texts(self):
        return " | ".join(e["text"] for e in projects.entries(self.pid)[-6:])

    def test_what_you_typed_meanwhile_stays(self):
        out = self.step(lambda: self.swap("ok", "bad"), lambda: _write(self.ws, "mine.txt", "v1\nan hour of typing\n"))
        self.assertEqual(out, "undone")
        self.assertEqual(_read(self.ws, "a.txt")[:3], "ok\n")
        self.assertEqual(_read(self.ws, "mine.txt"), "v1\nan hour of typing\n")
        self.assertIn("left as they are: mine.txt", self.texts())
        self.assertEqual([f["path"] if isinstance(f, dict) else f[0] for f in projects.steps(self.pid)[0]["files"]], ["a.txt"])
        self.step(lambda: self.swap("7", "seven"))                       # kept, in a commit of its own, before the next step
        self.assertIn("mine.txt", _git(self.ws, "log", "--name-only", "--format=%s"))
        self.assertNotIn("an hour", self.prompt)

    def test_what_changed_while_the_check_ran_stays(self):
        self.assertEqual(self.step(lambda: self.swap("ok", "bad"), check=lambda: _write(self.ws, "chat.txt", "from the chat\n")), "undone")
        self.assertEqual(_read(self.ws, "chat.txt"), "from the chat\n")

    def test_the_same_file(self):
        self.assertEqual(self.step(lambda: self.swap("ok", "bad"), lambda: self.swap("7", "7, yours")), "undone")
        self.assertEqual(_read(self.ws, "a.txt"), "ok\n1\n2\n3\n4\n5\n6\n7, yours\n")

    def test_the_same_line_is_left_and_said(self):
        def both():
            self.swap("ok", "bad")
            _write(self.ws, "b.txt", "one\n")
        self.step(lambda: _write(self.ws, "b.txt", "zero\n"))
        projects.set_work(self.pid, check_cmd="head -1 a.txt | grep -q ok")
        self.assertEqual(self.step(both, lambda: _write(self.ws, "b.txt", "one and yours\n")), "undone")
        self.assertEqual(_read(self.ws, "a.txt")[:3], "ok\n")
        self.assertEqual(_read(self.ws, "b.txt"), "one and yours\n")
        self.assertIn("b.txt had been changed by you or the chat", self.report.call_args[0][1])

    def test_you_broke_it_not_the_step(self):
        out = self.step(lambda: self.swap("7", "seven"), lambda: self.swap("ok", "bad, by you"))
        self.assertEqual(out, "kept")
        self.assertIn("bad, by you", _read(self.ws, "a.txt"))
        self.assertIn("seven", _read(self.ws, "a.txt"))
        self.assertIn("without this step's changes too", self.texts())
        projects.set_work(self.pid, check_ok=1)
        self.assertEqual(self.step(lambda: None, lambda: self.swap("6", "six")), "kept")          # it changed nothing
        self.assertIn("six", _read(self.ws, "a.txt"))
        self.assertIn("not because of this step", self.texts())

    def test_a_step_that_commits_its_own_change(self):
        def commit(a, b):
            self.swap(a, b)
            _git(self.ws, "commit", "-qam", "its own")
        self.assertEqual(self.step(lambda: commit("7", "seven")), "committed")
        self.assertEqual(projects.get(self.pid)["stuck"], 0)
        self.assertEqual(self.step(lambda: commit("ok", "bad"), lambda: _write(self.ws, "mine.txt", "typed\n")), "undone")
        self.assertEqual(_read(self.ws, "a.txt")[:3], "ok\n")
        self.assertEqual(_read(self.ws, "mine.txt"), "typed\n")
        self.assertEqual(self.step(lambda: self.swap("6", "six")), "committed")

    def test_when_it_cant_be_told_nothing_is_thrown_away(self):
        with mock.patch.object(changes, "tree", return_value=""):
            self.assertEqual(self.step(lambda: self.swap("ok", "bad")), "kept")
        self.assertIn("bad", _read(self.ws, "a.txt"))
        self.assertIn("couldn't be told apart", self.texts())

    def test_through_the_real_rounds(self):
        """The step's own tool calls are what marks its changes."""
        path = os.path.join(self.ws, "a.txt")
        replies = iter([{"content": "", "tool_calls": [{"id": "1", "function": {"name": "edit_file", "arguments": json.dumps(
            {"path": path, "find": "ok", "replace": "bad"})}}]}, {"content": "Done."}])

        def chat(payload, narrator=None):
            if payload["messages"][-1].get("role") == "tool":
                _write(self.ws, "mine.txt", "typed while it thought\n")
            return next(replies)

        def respond(text, p, ws):
            payload = {"model": "m", "messages": [{"role": "user", "content": text}],
                       "tools": [{"type": "function", "function": {"name": "edit_file"}}]}
            with mock.patch.object(rounds, "_chat_completion", side_effect=chat), mock.patch.object(rounds, "_log_tool_call"), \
                    mock.patch.object(files, "_ask", return_value=True), interrupts.using(kind="work"), \
                    turnctx.begin(job="project #1", private=False, workspace=ws, max_rounds=5):
                return rounds._tool_rounds(payload, "m"), {"ran": True, "cut": False}
        self.assertEqual(worker.step(self.pid, respond=respond), "undone")
        self.assertEqual(_read(self.ws, "a.txt")[:3], "ok\n")
        self.assertEqual(_read(self.ws, "mine.txt"), "typed while it thought\n")
        self.assertEqual(changes.working, {})


del Base, _Temp

if __name__ == "__main__":
    unittest.main()
