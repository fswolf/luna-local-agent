"""The safety rules that hang off a turn: who owns it, what it may do,
what it has seen. No model, no UI, no network - just the rules.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import threading
import unittest
from unittest import mock

import sys  # noqa: E402

# The repo on the path, so this also runs on its own: python tests/<this file>
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE as _FAKE  # noqa: E402  (first: no real servers)

import config  # noqa: E402
import tools  # noqa: E402
from core import turnctx  # noqa: E402
from tools import files, web  # noqa: E402

HOME = os.path.expanduser("~")


def _register(name, outside=False, group="Test"):
    calls = []

    def run(**kw):
        calls.append(turnctx.current())
        return "ok"

    tools.register_external(name, f"test tool {name}", {}, run=run, group=group, outside=outside)
    return calls


class TurnLifetime(unittest.TestCase):
    def test_turn_ends_with_its_block(self):
        with turnctx.begin(job="backup"):
            self.assertEqual(turnctx.current().job, "backup")
        self.assertIsNone(turnctx.current().job)
        self.assertFalse(turnctx.active())

    def test_other_threads_never_inherit_a_turn(self):
        seen = {}
        with turnctx.begin(job="backup", remote="discord", approver=lambda *a: True, seen="x"):
            t = threading.Thread(target=lambda: seen.update(job=turnctx.current().job,
                                                            remote=turnctx.current().remote,
                                                            approver=turnctx.current().approver,
                                                            seen=turnctx.current().seen))
            t.start()
            t.join()
        self.assertEqual(seen, {"job": None, "remote": None, "approver": None, "seen": None})

    def test_ensure_keeps_the_callers_passes(self):
        with turnctx.begin(job="backup"):
            with turnctx.ensure(source="typed") as turn:
                self.assertEqual(turn.job, "backup")

    def test_outside_a_turn_nothing_sticks(self):
        turnctx.current().seen = "page"
        self.assertIsNone(turnctx.current().seen)


class Taint(unittest.TestCase):
    def test_outside_tool_marks_its_turn_only(self):
        _register("t_outside", outside=True)
        with turnctx.begin():
            tools.call("t_outside", "{}")
            self.assertEqual(turnctx.current().seen, "t_outside")
        with turnctx.begin():
            self.assertIsNone(turnctx.current().seen)

    def test_web_asks_once_files_and_outside_content_mix(self):
        with turnctx.begin():
            self.assertTrue(web._may_send("search", "cats"))          # plain research
            turnctx.current().read_local = True
            self.assertTrue(web._may_send("search", "cats"))          # plain file reading
            turnctx.current().seen = "read_page"
            with mock.patch("ui.ask_approval", return_value=False) as asked:
                self.assertFalse(web._may_send("search", "cats"))
                asked.assert_called_once()

    def test_a_work_step_reading_its_own_workspace_can_still_search(self):
        # its own code isn't "your files": a stuck step can search, then open a page, with nobody to ask
        import tempfile
        ws = tempfile.mkdtemp(dir=HOME)
        self.addCleanup(__import__("shutil").rmtree, ws, True)
        mine = os.path.join(ws, "game.js")
        open(mine, "w").write("loop();")
        other = tempfile.NamedTemporaryFile(dir=HOME, suffix=".txt", delete=False).name
        self.addCleanup(os.remove, other)
        with turnctx.begin(job="project #4", workspace=ws):
            self.assertTrue(files._ask_read("read", mine))
            self.assertFalse(turnctx.current().read_local)
            turnctx.current().seen = "web_search"
            self.assertTrue(web._may_send("read the page", "https://example.org"))
            with mock.patch.object(files, "_mode", return_value="allow"):
                self.assertFalse(files._ask_read("read", other))       # anywhere else: refused in a work step
            self.assertFalse(turnctx.current().read_local)
            self.assertIn("outside your project folder", turnctx.current().refused)

    def test_search_says_it_is_for_code_too(self):
        desc = tools._REGISTRY["web_search"]["spec"]["function"]["description"]
        self.assertIn("an error message", desc)


class FileWrites(unittest.TestCase):
    def setUp(self):
        self.jobdir = os.path.join(HOME, "luna-jobs-test")
        self.inside = os.path.join(self.jobdir, "report.txt")
        self.elsewhere = os.path.join(HOME, "notes-test.txt")
        self._dirs = config.FILES_JOB_WRITE_DIRS
        config.FILES_JOB_WRITE_DIRS = [self.jobdir]
        files.allow_all(False)

    def tearDown(self):
        config.FILES_JOB_WRITE_DIRS = self._dirs
        files.allow_all(False)

    def test_job_writes_only_in_its_folder_and_only_in_its_turn(self):
        with turnctx.begin(job="nightly"):
            self.assertTrue(files._job_may_write(self.inside))
            self.assertFalse(files._job_may_write(self.elsewhere))
        self.assertFalse(files._job_may_write(self.inside))         # turn over: no pass

    def test_job_pass_does_not_leak_to_another_thread(self):
        out = {}
        with turnctx.begin(job="nightly"):
            t = threading.Thread(target=lambda: out.update(ok=files._job_may_write(self.inside)))
            t.start()
            t.join()
        self.assertFalse(out["ok"])

    def test_allow_all_steps_aside_for_outside_content(self):
        files.allow_all(True)
        with mock.patch("ui.ask_approval", return_value=False) as asked:
            with turnctx.begin():
                self.assertTrue(files._ask("write", self.elsewhere, []))
                asked.assert_not_called()
                turnctx.current().seen = "read_page"
                self.assertFalse(files._ask("write", self.elsewhere, []))
                asked.assert_called_once()

    def test_discord_auto_approve_steps_aside_for_outside_content(self):
        with mock.patch.object(config, "FILES_AUTO_APPROVE_SOURCES", ["discord"]), \
                mock.patch("ui.ask_approval", return_value=False):
            with turnctx.begin(remote="discord"):
                self.assertTrue(files._ask("write", self.elsewhere, []))
                turnctx.current().seen = "mcp tool"
                self.assertFalse(files._ask("write", self.elsewhere, []))

    def test_discord_approver_answers_for_its_turn(self):
        asked = []
        approver = lambda kind, title, body, guarded: asked.append(kind) or False  # noqa: E731
        with turnctx.begin(remote="discord", approver=approver):
            self.assertFalse(files._ask("write", self.elsewhere, []))
        self.assertEqual(asked, ["write"])

    def test_deny_list(self):
        for path in ("~/.ssh/id_rsa", "~/.env", "~/.bashrc", "/etc/passwd"):
            with self.assertRaises(files.Refused, msg=path):
                files.resolve(path)

    def test_deny_list_covers_the_nano_wallet(self):
        # the Nano node keeps wallets.ldb in ~/Nano, ~/Library/Nano or %LOCALAPPDATA%\Nano
        for path in ("~/Nano/wallets.ldb", "~/Library/Nano/wallets.ldb",
                     "~/AppData/Local/Nano/wallets.ldb"):
            with self.assertRaises(files.Refused, msg=path):
                files.resolve(path)
        files.resolve("~/nanobot/notes.txt")          # a whole folder name, not a prefix


class Ceiling(unittest.TestCase):
    def test_a_narrow_turn_cannot_attach_tools_outside_it(self):
        _register("t_allowed", group="T1")
        _register("t_forbidden", group="T2")
        with turnctx.begin():
            tools.begin_turn(track=False)
            sent = [s["function"]["name"] for s in tools.specs(only=["t_allowed"], query="anything")]
            self.assertEqual(sent, ["t_allowed"])
            self.assertFalse(tools.attach("t_forbidden"))
            self.assertFalse(tools.attach("made_up_tool"))

    def test_routing_state_never_outlives_its_turn(self):
        _register("t_allowed2", group="T3")
        with turnctx.begin():
            tools.begin_turn()
            tools.specs(query="anything")
        with turnctx.begin():
            tools.begin_turn(track=False)
            tools.specs(only=["t_allowed2"], query="anything")
            self.assertFalse(tools.attach("t_allowed"))     # in the earlier turn's pool, not this one's


class ChatTurn(unittest.TestCase):
    """A whole stream-chat turn through llm.ask against a fake model server:
    it starts marked as outside content, and a tool outside its list is refused."""

    def test_chat_turn(self):
        import http.server
        probe = _register("t_probe", group="T4")
        forbidden = _register("t_secret", group="T5")
        plan = iter([["t_secret", "t_probe"], []])

        class Fake(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"data":[{"id":"fake"}]}')

            def do_POST(self):
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls = next(plan, [])
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()

                def ev(d):
                    self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")

                if calls:
                    ev({"choices": [{"delta": {"tool_calls": [
                        {"index": i, "id": f"c{i}", "type": "function",
                         "function": {"name": n, "arguments": "{}"}} for i, n in enumerate(calls)]}}]})
                else:
                    ev({"choices": [{"delta": {"content": "Done."}}]})
                ev({"choices": [{"delta": {}, "finish_reason": "stop"}]})
                self.wfile.write(b"data: [DONE]\n\n")

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}/v1/chat/completions"
        _FAKE.append(f"http://127.0.0.1:{srv.server_address[1]}/")

        import llm
        from llm import streaming
        with mock.patch.object(streaming, "LM_URL", url), \
                mock.patch.object(config, "ADAPTIVE_ENABLED", False, create=True):
            answer = llm.ask("hi", "fake", context=[], tools_allowed=["t_probe"], remember=False,
                             source="chat:test")
        srv.shutdown()
        srv.server_close()

        self.assertEqual(answer, "Done.")
        self.assertEqual(forbidden, [])                       # never ran
        self.assertEqual(len(probe), 1)
        self.assertEqual(probe[0].seen, "stream chat")        # started marked
        self.assertFalse(probe[0].private)


class EveryGuardReadsTheTurn(unittest.TestCase):
    """Each place that asks "who owns this turn, what has it seen" gets the
    answer from the turn. These broke silently once: they still read the
    old module globals through getattr(..., None), which never raises and
    always said "nobody, nothing"."""

    def test_shell_hands_outside_content_to_the_approver(self):
        from tools import shell
        asked = []
        approver = lambda kind, title, body, guarded: asked.append(guarded) or False  # noqa: E731
        with turnctx.begin(remote="discord", approver=approver):
            shell._run_command("echo hi")
            turnctx.current().seen = "read_page"
            shell._run_command("echo hi")
        self.assertEqual(asked, [False, True])

    def test_shell_auto_approve_steps_aside_for_outside_content(self):
        from tools import shell
        with mock.patch.object(config, "SHELL_AUTO_APPROVE_SOURCES", ["discord"], create=True), \
                mock.patch("ui.ask_approval", return_value=False) as asked, \
                mock.patch("subprocess.Popen") as ran:
            with turnctx.begin(remote="discord", seen="read_page"):
                out = shell._run_command("echo hi")
        asked.assert_called_once()
        ran.assert_not_called()
        self.assertIn("didn't approve", out)

    def test_toys_refuse_after_outside_content(self):
        from plugins import _toys
        with turnctx.begin():
            self.assertEqual(_toys.blocked(), "")
            turnctx.current().seen = "read_page"
            self.assertIn("outside content", _toys.blocked())

    def test_mcp_tools_ask_the_turns_approver(self):
        from core import mcpclient
        asked = []
        approver = lambda kind, title, body, guarded: asked.append(kind) or True  # noqa: E731
        with turnctx.begin(remote="discord", approver=approver):
            self.assertTrue(mcpclient._approve("srv", "do_thing", {}))
        self.assertEqual(asked, ["mcp"])

    def test_nothing_reads_the_old_globals(self):
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # state.py's globals are gone: a turn's passes are on the turn
        # (turnctx), its stop switches on its own Stop (interrupts).
        old = re.compile(r"state\.(job|remote|untrusted)\b|getattr\(state, \"(job|remote|untrusted)\"|^\s*import state\b")
        found = []
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in (".git", "llama", "tests", "__pycache__") and not d.startswith(".")]
            for name in names:
                path = os.path.join(folder, name)
                # llm.py: the pre-split file. core/turnctx.py names the old globals it replaced.
                if not name.endswith(".py") or name == "llm.py" and folder == root or name == "turnctx.py":
                    continue
                with open(path, encoding="utf-8", errors="replace") as f:
                    for n, line in enumerate(f, 1):
                        if old.search(line):
                            found.append(f"{os.path.relpath(path, root)}:{n}: {line.strip()}")
        self.assertEqual(found, [], "use turnctx.current() or interrupts.current() instead")


if __name__ == "__main__":
    unittest.main()


class JobTurnsStartClean(unittest.TestCase):
    """A job turn isn't stream chat (2026-12-23: every project step and scheduled job was marked
    "this turn has read outside content (stream chat)" from its first token, so any read outside
    its folder popped an approval nobody was there to answer)."""

    def _ask(self, **begin):
        with turnctx.begin(**begin) as turn, \
                mock.patch("llm.turns._generate", lambda *x: "ok"), \
                mock.patch("tools.specs", lambda *x, **k: []), mock.patch("tools.begin_turn"), \
                mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
                mock.patch("llm.turns._tool_rounds", lambda payload, *x: "ok"):
            import llm
            llm.ask("a prompt", "fake", context=[], tools_allowed=[], remember=False)
            return turn.seen

    def test_your_own_job_starts_clean(self):
        self.assertIsNone(self._ask(source="job:project #4", job="project #4"))

    def test_a_game_or_script_job_starts_marked_with_what_it_is(self):
        self.assertEqual(self._ask(source="job:minecraft", job="minecraft", outside="the minecraft turn's prompt"),
                         "the minecraft turn's prompt")

    def test_stream_chat_still_starts_marked(self):
        self.assertEqual(self._ask(source="pomf"), "stream chat")

    def test_who_says_their_prompt_is_their_own(self):
        from core import assistant
        got = []
        def fake_ask(*a, **k):
            got.append(turnctx.current().outside)
            return "ok"
        with mock.patch.object(assistant, "ask", fake_ask), mock.patch.object(assistant, "_hold"), \
                mock.patch.object(assistant, "_gone", return_value=None), \
                mock.patch.object(assistant.ui, "replace_message", create=True), \
                mock.patch.object(assistant.ui, "end_message", create=True), \
                mock.patch.object(assistant.ui, "extend_message", create=True):
            assistant.respond_to_job("p", "m", "project #4", [], speak=False, outside=False)
            assistant.respond_to_job("p", "m", "minecraft", [], speak=False)
            assistant.respond_to_job("p", "m", "backup", [], speak=False, outside="the job's script output")
        self.assertEqual(got, [None, "the minecraft turn's prompt", "the job's script output"])


class RelativePathsInAWorkStep(unittest.TestCase):
    """2026-12-23: a step asked for tests/pages.json and got ~/ai-voice/tests/pages.json (Luna's own
    folder, where it was started), then went searching ~/ai-voice/tests."""

    def setUp(self):
        import tempfile, shutil
        self.ws = tempfile.mkdtemp(dir=HOME)
        self.addCleanup(shutil.rmtree, self.ws, True)
        os.makedirs(os.path.join(self.ws, "tests"))

    def test_relative_means_the_project_folder(self):
        with turnctx.begin(job="project #4", workspace=self.ws):
            self.assertEqual(files.resolve("tests/pages.json"), os.path.join(os.path.realpath(self.ws), "tests", "pages.json"))
            self.assertEqual(files.resolve("."), os.path.realpath(self.ws))
            self.assertEqual(files.resolve("~/notes.txt"), os.path.join(HOME, "notes.txt"))       # ~ is still home
            self.assertEqual(files.resolve(os.path.join(HOME, "x")), os.path.join(HOME, "x"))    # absolute stays

    def test_out_of_a_work_step_nothing_changes(self):
        # from the folder Luna runs in, as before
        here = os.getcwd()
        os.chdir(self.ws)
        self.addCleanup(os.chdir, here)
        with turnctx.begin(source="typed"):
            self.assertEqual(files.resolve("tests/pages.json"), os.path.join(os.path.realpath(self.ws), "tests", "pages.json"))
        with turnctx.begin(source="job:backup", job="backup"):                 # a job without a workspace too
            self.assertEqual(files.resolve("notes.txt"), os.path.join(os.path.realpath(self.ws), "notes.txt"))

    def test_the_deny_list_still_has_its_say(self):
        with turnctx.begin(job="project #4", workspace=self.ws):
            with self.assertRaises(files.Refused):
                files.resolve("../.ssh/id_ed25519")
            with self.assertRaises(files.Refused):
                files.resolve(".env")

    def test_the_tools_use_it(self):
        open(os.path.join(self.ws, "tests", "pages.json"), "w").write("[]")
        with turnctx.begin(job="project #4", workspace=self.ws):
            self.assertIn("[]", tools.call("read_file", json.dumps({"path": "tests/pages.json"})))


class NoPopupsInBackgroundWork(unittest.TestCase):
    """2026-12-23: a work step's read outside its folder put up a popup ("search ~/ai-voice/tests")
    nobody was there to answer; it waited 25 seconds and counted as a no. Now it's refused at once,
    the model is told why, and nobody is asked."""

    def setUp(self):
        import tempfile, shutil
        self.ws = tempfile.mkdtemp(dir=HOME)
        self.other = tempfile.mkdtemp(dir=HOME)
        for d in (self.ws, self.other):
            self.addCleanup(shutil.rmtree, d, True)
        open(os.path.join(self.ws, "game.js"), "w").write("loop();")
        open(os.path.join(self.other, "notes.txt"), "w").write("private")
        self.popups = []
        import ui
        self.real = ui.ask_approval
        p = mock.patch("ui.approval.view")
        self.view = p.start()
        self.addCleanup(p.stop)
        self.view.app = object()                      # an app is running: a popup would really go up
        class Tripwire:
            def __enter__(self):
                raise AssertionError("a popup went up")
            def __exit__(self, *a):
                return False
        q = mock.patch("ui.approval._approval_lock", Tripwire())
        q.start()
        self.addCleanup(q.stop)

    def step(self):
        return turnctx.begin(source="job:project #4", job="project #4", workspace=self.ws)

    def test_a_read_outside_the_folder_is_refused_with_why(self):
        with self.step(), mock.patch.object(files, "_mode", return_value="ask"):
            out = tools.call("read_file", json.dumps({"path": os.path.join(self.other, "notes.txt")}))
        self.assertTrue(out.startswith("Refused, nobody here to say yes"), out)
        self.assertIn("outside your project folder", out)
        self.assertNotIn("The user didn't allow", out)

    def test_a_read_outside_is_refused_even_with_read_on_allow(self):
        with self.step(), mock.patch.object(files, "_mode", return_value="allow"):
            out = tools.call("read_file", json.dumps({"path": os.path.join(self.other, "notes.txt")}))
            self.assertFalse(turnctx.current().read_local)
        self.assertIn("outside your project folder", out)
        self.assertNotIn("private", out)

    def test_its_own_git_folder_can_still_be_read(self):
        os.makedirs(os.path.join(self.ws, ".git"))
        open(os.path.join(self.ws, ".git", "HEAD"), "w").write("ref: refs/heads/work")
        with self.step():
            self.assertIn("refs/heads/work", tools.call("read_file", json.dumps({"path": ".git/HEAD"})))

    def test_a_write_outside_the_folder_is_refused_with_why(self):
        with self.step():
            out = tools.call("write_file", json.dumps({"path": os.path.join(self.other, "x.txt"), "content": "x"}))
        self.assertIn("outside your project folder", out)
        self.assertFalse(os.path.exists(os.path.join(self.other, "x.txt")))

    def test_inside_the_folder_nothing_changes(self):
        with self.step(), mock.patch.object(files, "_mode", return_value="ask"):
            self.assertIn("loop();", tools.call("read_file", json.dumps({"path": "game.js"})))
            tools.call("write_file", json.dumps({"path": "new.js", "content": "x"}))
        self.assertTrue(os.path.exists(os.path.join(self.ws, "new.js")))

    def test_a_command_that_would_ask_is_refused(self):
        with self.step():
            out = tools.call("run_command", json.dumps({"command": "ls", "folder": self.other}))
        self.assertIn("Refused, nobody here to say yes", out)
        self.assertIn("A command runs on its own only inside", out)

    def test_no_mood_hit_for_a_no_nobody_gave(self):
        from mind import mood
        with self.step(), mock.patch.object(mood, "note_denied") as noted:
            tools.call("write_file", json.dumps({"path": os.path.join(self.other, "x.txt"), "content": "x"}))
        noted.assert_not_called()

    def test_outside_a_work_step_it_still_asks(self):
        import ui
        with turnctx.begin(source="typed"), self.assertRaisesRegex(AssertionError, "a popup went up"):
            ui.ask_approval("read ~/notes.txt", ["x"])          # the popup really goes up

    def test_a_search_that_would_ask_is_refused(self):
        with self.step():
            turnctx.current().read_local = True                   # a localhost page it opened, say
            turnctx.current().seen = "web_search"
            out = tools.call("web_search", json.dumps({"query": "requestAnimationFrame timestamp"}))
        self.assertIn("Refused, nobody here to say yes", out)
        self.assertIn("going out to the web needs a yes", out)
