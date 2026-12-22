"""Long turns and project rules: big tool output kept whole in a file
(core/spill.py), a turn's oldest results cut to fit the window
(llm/compact.py), read_file by lines, and what the chat may do in a
project's folder without asking (mind/allow.py). Temporary folders only."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
from core import spill  # noqa: E402
from core import turnctx  # noqa: E402
from llm import compact  # noqa: E402
from mind import allow  # noqa: E402
from mind import projects  # noqa: E402
from mind import workspace  # noqa: E402
from tools import files  # noqa: E402
from tools import shell  # noqa: E402

HOME = workspace.HOME


class Kept(unittest.TestCase):
    def setUp(self):
        self.agent = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.agent, True)
        p = mock.patch.object(config, "AGENT_DIR", self.agent)
        p.start()
        self.addCleanup(p.stop)

    def test_small_output_goes_as_it_is(self):
        with turnctx.begin(source="typed"):
            self.assertEqual(spill.fit("x", "short", 100), "short")
        self.assertFalse(os.path.exists(spill.folder()))

    def test_big_output_is_kept_and_previewed(self):
        text = "".join(f"line {i}\n" for i in range(5000))
        with turnctx.begin(source="typed"):
            out = spill.fit("run_command", text, 2000)
        self.assertLess(len(out), 2600)
        self.assertIn("line 0", out)
        self.assertIn("line 4999", out)                 # the end, where errors are
        self.assertIn("5001 lines", out)
        kept = os.listdir(spill.folder())
        self.assertEqual(len(kept), 1)
        with open(os.path.join(spill.folder(), kept[0])) as f:
            self.assertEqual(f.read(), text)

    def test_not_from_someone_elses_turn(self):
        with turnctx.begin(source="discord", private=False):
            out = spill.fit("x", "y" * 5000, 1000)
        self.assertIn("the middle isn't shown", out)
        self.assertFalse(os.path.exists(spill.folder()))

    def test_the_folder_is_kept_small(self):
        with turnctx.begin(source="typed"), mock.patch.object(spill, "KEEP", 3):
            for i in range(6):
                spill.save("x", str(i))
        self.assertEqual(len(os.listdir(spill.folder())), 3)

    def test_a_commands_whole_output(self):
        with turnctx.begin(source="typed"):
            code, text, _status = shell.execute(["/bin/sh", "-c", "seq 1 20000"], self.agent, 30, 500,
                                                whole="run_command")
        self.assertEqual(code, 0)
        self.assertIn("20000", text)
        self.assertIn("is saved in", text)
        kept = os.listdir(spill.folder())
        with open(os.path.join(spill.folder(), kept[0])) as f:
            self.assertEqual(f.read().split(), [str(i) for i in range(1, 20001)])
        with turnctx.begin(source="typed"):                         # small output: nothing kept
            shell.execute(["/bin/sh", "-c", "echo hi"], self.agent, 30, 500, whole="run_command")
        self.assertEqual(len(os.listdir(spill.folder())), 1)


class ReadByLines(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=HOME)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "log.txt")
        with open(self.path, "w") as f:
            f.write("".join(f"row {i}\n" for i in range(1, 4001)))
        p = mock.patch.object(files, "_ask_read", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def test_a_range(self):
        out = files._read_file(self.path, "200-202")
        self.assertIn("lines 200-202 of 4000", out)
        self.assertIn("   200  row 200", out)
        self.assertNotIn("row 203", out)

    def test_too_long_says_where_to_go_on(self):
        out = files._read_file(self.path)
        self.assertIn("read the rest with part", out)
        out = files._read_file(self.path, "1-4000")
        self.assertIn("read on from", out)

    def test_bad_ranges(self):
        self.assertIn("no line 9000", files._read_file(self.path, "9000-9001"))
        self.assertIn("lines, like", files._read_file(self.path, "the middle"))

    def test_a_big_file_by_parts(self):
        big = os.path.join(self.dir, "big.txt")
        with open(big, "w") as f:
            f.write("x" * 100 + "\n" * 3000 + "end\n" + "y" * (files.MAX_READ_BYTES))
        self.assertIn("read a part of it", files._read_file(big))
        self.assertIn("end", files._read_file(big, "3001-3001"))


class Compacting(unittest.TestCase):
    def setUp(self):
        self.agent = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.agent, True)
        for p in (mock.patch.object(config, "AGENT_DIR", self.agent),
                  mock.patch.object(config, "GENERATION", {"max_tokens": 1000})):
            p.start()
            self.addCleanup(p.stop)

    def payload(self, rounds=5, size=6000):
        msgs = [{"role": "system", "content": "you are luna"}, {"role": "user", "content": "fix it"}]
        for i in range(rounds):
            msgs.append({"role": "assistant", "content": "", "tool_calls": [
                {"id": f"c{i}", "type": "function",
                 "function": {"name": "write_file", "arguments": json.dumps({"path": "~/a.py", "content": "z" * size})}}]})
            msgs.append({"role": "tool", "tool_call_id": f"c{i}", "name": "read_file", "content": f"result {i} " + "r" * size})
        return {"messages": msgs}

    def test_the_oldest_go_first_and_the_newest_stay(self):
        p = self.payload()
        with turnctx.begin(source="typed"):
            cut = compact.fit(p, n=12000)
        self.assertGreater(cut, 0)
        tools_ = [m for m in p["messages"] if m["role"] == "tool"]
        self.assertIn("cut to make room", tools_[0]["content"])
        self.assertIn("tool-output", tools_[0]["content"])           # where the whole of it went
        self.assertEqual(len(tools_[-1]["content"]), len("result 4 ") + 6000)   # the newest two untouched
        self.assertEqual(len(tools_[-2]["content"]), len("result 3 ") + 6000)
        args = json.loads(p["messages"][2]["tool_calls"][0]["function"]["arguments"])
        self.assertIn("left out to make room", args["content"])
        self.assertEqual(args["path"], "~/a.py")                    # small arguments kept, still valid JSON

    def test_the_turns_own_record_isnt_touched(self):
        p = self.payload()
        record = p["messages"][2]["tool_calls"]                     # rounds.py keeps this same list
        before = json.dumps(record)
        compact.fit(p, n=12000)
        self.assertEqual(json.dumps(record), before)
        self.assertIsNot(p["messages"][2]["tool_calls"], record)

    def test_nothing_when_it_fits_or_the_window_is_unknown(self):
        p = self.payload(rounds=1, size=100)
        before = json.dumps(p)
        self.assertEqual(compact.fit(p, n=100000), 0)
        self.assertEqual(compact.fit(p, n=0), 0)
        self.assertEqual(json.dumps(p), before)

    def test_result_limit_follows_the_window(self):
        self.assertEqual(compact.result_limit(0), compact.MAX_RESULT_CHARS)
        self.assertEqual(compact.result_limit(4096), compact.MIN_RESULT_CHARS)
        self.assertEqual(compact.result_limit(32768), int(32768 * compact.RESULT_SHARE * 3.5))

    def test_in_the_rounds(self):
        from core import interrupts
        from llm import rounds

        big = "x" * 50000
        call = {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "~/x"}'}}
        replies = iter([{"content": "", "tool_calls": [call]}, {"content": "Done."}])
        seen = []

        def answer(payload, narrator=None):
            seen.append([m["content"] for m in payload["messages"] if m.get("role") == "tool"])
            return next(replies)

        payload = {"model": "m", "messages": [{"role": "user", "content": "read it"}],
                   "tools": [{"type": "function", "function": {"name": "read_file"}}]}
        with mock.patch.object(rounds, "_chat_completion", side_effect=answer), \
                mock.patch.object(rounds.tools, "call", return_value=big), \
                mock.patch.object(rounds, "_log_tool_call"), \
                mock.patch.object(compact, "window", return_value=32768):
            with interrupts.using(kind="typed"), turnctx.begin(source="typed"):
                rounds._tool_rounds(payload, "m")
        self.assertLess(len(seen[-1][0]), 20000)
        self.assertIn("is saved in", seen[-1][0])

    def test_said_once_a_turn(self):
        from core import interrupts
        from llm import rounds

        call = lambda i: {"id": f"c{i}", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "~/x"}'}}  # noqa: E731
        replies = iter([{"content": "", "tool_calls": [call(i)]} for i in range(4)] + [{"content": "Done."}])
        said = []
        payload = {"model": "m", "messages": [{"role": "user", "content": "read it"}],
                   "tools": [{"type": "function", "function": {"name": "read_file"}}]}
        with mock.patch.object(rounds, "_chat_completion", side_effect=lambda p, n=None: next(replies)), \
                mock.patch.object(rounds.tools, "call", return_value="r" * 3000), \
                mock.patch.object(rounds, "_log_tool_call"), \
                mock.patch.object(compact, "fit", return_value=2), \
                mock.patch.object(rounds, "_made_room", side_effect=said.append), \
                mock.patch.object(config, "MAX_TOOL_ROUNDS", 10):
            with interrupts.using(kind="typed"), turnctx.begin(source="typed"):
                rounds._tool_rounds(payload, "m")
        self.assertEqual(said, [2])


class Rules(unittest.TestCase):
    def test_matching(self):
        self.assertTrue(allow.matches("pytest", "pytest"))
        self.assertFalse(allow.matches("pytest -x", "pytest"))
        self.assertTrue(allow.matches("pytest -x tests/test_a.py", "pytest *"))
        self.assertTrue(allow.matches("npm   test", "npm test"))
        for bad in ("pytest; rm -rf x", "pytest && x", "pytest | tee x", "pytest > out", "pytest $(x)",
                    "pytest `x`", "pytest ~/x", "pytest *.py", "pytest\nrm x"):
            self.assertFalse(allow.matches(bad, "pytest *"), bad)
        self.assertFalse(allow.matches("npm testing", "npm test *"))

    def test_cleaning(self):
        self.assertEqual(allow.clean_rule("  git   diff  * "), "git diff *")
        for bad in ("", "rm -rf ~", "make && x", "a" * 300):
            with self.assertRaises(ValueError, msg=bad):
                allow.clean_rule(bad)


class InAProject(unittest.TestCase):
    def setUp(self):
        self.ws = os.path.realpath(tempfile.mkdtemp(prefix="luna-allow-test-", dir=HOME))
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.db = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.db, True)
        self.said = []
        for p in (mock.patch.object(projects, "DB_FILE", os.path.join(self.db, "projects.db")),
                  mock.patch("ui.add_message", lambda who, text: self.said.append(text)),
                  mock.patch("ui.ask_approval", return_value=False),
                  mock.patch.object(workspace, "sandbox_ok", return_value=(False, "no bwrap"))):
            p.start()
            self.addCleanup(p.stop)
        self.pid, _ = projects.start("the site", "")
        projects.set_work(self.pid, workspace=self.ws)

    def test_nothing_without_rules(self):
        with turnctx.begin(source="typed"):
            self.assertIn("didn't approve", shell._run_command("echo hi", folder=self.ws))
            self.assertFalse(files._ask("write", os.path.join(self.ws, "a.txt"), ["x"]))

    def test_a_command_rule(self):
        allow.save(self.pid, commands=["echo *"])
        with turnctx.begin(source="typed"):
            out = shell._run_command("echo hello there", folder=self.ws)
            self.assertIn("hello there", out)
            self.assertTrue(any("without asking" in s for s in self.said))
            self.assertIn("didn't approve", shell._run_command("echo hi > x.txt", folder=self.ws))
            self.assertIn("didn't approve", shell._run_command("echo hi", folder=HOME))   # not its folder

    def test_write_rule(self):
        allow.save(self.pid, writes=True)
        with turnctx.begin(source="typed"):
            self.assertTrue(files._ask("write", os.path.join(self.ws, "a.txt"), ["x"]))
            self.assertFalse(files._ask("write", os.path.join(self.ws, ".git", "config"), ["x"]))
            self.assertFalse(files._ask("write", os.path.join(HOME, "elsewhere.txt"), ["x"]))

    def test_not_after_outside_content_or_on_other_turns(self):
        allow.save(self.pid, writes=True, commands=["echo *"])
        target = os.path.join(self.ws, "a.txt")
        with turnctx.begin(source="typed") as turn:
            turn.seen = "a web page"
            self.assertFalse(files._ask("write", target, ["x"]))
            self.assertIn("didn't approve", shell._run_command("echo hi", folder=self.ws))
        for fields in ({"job": "backup", "private": False}, {"source": "discord", "private": False}):
            with turnctx.begin(**fields):
                self.assertIsNone(allow.write_allowed(target))
                self.assertEqual(allow.command_allowed("echo hi", self.ws), (None, ""))

    def test_a_coding_turn_is_told_the_rules(self):
        from mind import coding

        allow.save(self.pid, writes=True, commands=["pytest *"])
        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""):
            args = {"path": os.path.join(self.ws, "a.py")}
            coding.before_call("read_file", args)
            said = coding.after_call("read_file", args, "contents")
        self.assertIn("without asking here: file changes in the folder, and these commands", said)
        self.assertIn("pytest *", said)

    def test_slash_and_page(self):
        from commands import memory
        from web import projects_web

        memory._project_work(f"/projects allow {self.pid} pytest *", ["/projects", "allow", str(self.pid), "pytest", "*"])
        self.assertEqual(allow.rules(projects.get(self.pid))["commands"], ["pytest *"])
        memory._project_work(f"/projects allow {self.pid} rm -rf ~; x", ["/projects", "allow", str(self.pid), "rm"])
        self.assertTrue(any("Not changed" in s for s in self.said))
        memory._project_work(f"/projects allow {self.pid} writes", ["/projects", "allow", str(self.pid), "writes"])
        self.assertTrue(allow.rules(projects.get(self.pid))["writes"])
        ok, _ = projects_web._act({"action": "allow_save", "id": self.pid, "writes": False, "commands": "npm test\ngit diff *"})
        self.assertTrue(ok)
        self.assertEqual(allow.rules(projects.get(self.pid)), {"writes": False, "commands": ["npm test", "git diff *"]})
        ok, why = projects_web._act({"action": "allow_save", "id": self.pid, "writes": True, "commands": "make | tee x"})
        self.assertFalse(ok)
        memory._project_work(f"/projects disallow {self.pid} all", ["/projects", "disallow", str(self.pid), "all"])
        self.assertEqual(allow.rules(projects.get(self.pid)), {"writes": False, "commands": []})


if __name__ == "__main__":
    unittest.main()
