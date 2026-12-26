"""Fixes from a project's work, as training examples (training/fixes.py): the change cut down to what
mattered, the short way there really run in a copy, waiting on the Examples page."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from mind import projects, workspace
from tests.test_project_work import _Temp
from training import dataset, export, fixes
from web import dataset_web, projects_web

CODE = '''"""Totals for the shop."""
RATE = 0.05


def total(prices):
    s = 0
    for p in prices:
        s -= p
    return s


def tax(prices):
    return total(prices) * RATE


%s
''' % "\n\n\n".join(f"def other_{i}(x):\n    y = x + {i}\n    return y" for i in range(20))
CHECK = "import sys; sys.path.insert(0, '.'); from shop import total; assert total([1, 2]) == 3, 'total is wrong'"


class Pieces(unittest.TestCase):
    def test_all_of_them_is_the_new_text(self):
        for old, new in (("a\nb\nc", "a\nB\nc\nd"), ("", "x\ny"), ("a\nb\nc\n", "c\n"), ("a\nb", "x\ny\nz\nb"),
                         ("a\r\nb\r\n", "a\r\nc\r\n"), ("same", "same")):
            units = fixes.pieces(old, new)
            self.assertEqual(fixes.rebuilt(old, units), new)
            self.assertEqual(fixes.rebuilt(old, []), old)

    def test_only_what_is_needed_stays(self):
        for need in ({3}, {0, 19}, {4, 5, 11}, set(range(20))):
            runs = []
            got = fixes.smallest(list(range(20)), lambda u: runs.append(1) or need <= set(u))
            self.assertEqual(set(got), need)
            self.assertLess(len(runs), 500)

    def test_the_edit_is_the_only_place_that_matches(self):
        now = "f();\nx = 1;\ng();\nx = 1;\nh();"
        find, replace = fixes._Fix._edit(now, "f();\nx = 1;\ng();\nx = 2;\nh();")
        self.assertEqual(now.count(find), 1)
        self.assertEqual(now.replace(find, replace), "f();\nx = 1;\ng();\nx = 2;\nh();")

    def test_an_added_line_has_somewhere_to_go(self):
        now = "a = 1\n\nb = 2\n"
        find, replace = fixes._Fix._edit(now, "a = 1\n\nc = 3\nb = 2\n")
        self.assertTrue(find.strip())
        self.assertEqual(now.replace(find, replace), "a = 1\n\nc = 3\nb = 2\n")


class Which(unittest.TestCase):
    def step(self, n, ok, commit="", outcome="kept"):
        return {"n": n, "check_ok": ok, "commit": commit, "outcome": outcome}

    def test_failing_then_passing_with_a_commit(self):
        steps = [self.step(6, 1, "f", "committed"), self.step(5, 0, "e"), self.step(4, 0, "", "undone"),
                 self.step(3, 1, "c", "committed"), self.step(2, 0, "b"), self.step(1, 1, "a", "committed")]
        self.assertEqual([(s["n"], [r["n"] for r in red]) for s, red in fixes.candidates(steps)], [(3, [2]), (6, [5])])

    def test_an_undone_failure_left_nothing_to_fix(self):
        self.assertEqual(fixes.candidates([self.step(1, 0, "a", "undone"), self.step(2, 1, "b", "committed")]), [])


@unittest.skipUnless(shutil.which("git"), "git isn't installed")
class Collected(_Temp):
    def setUp(self):
        super().setUp()
        self.site = os.path.join(self.ws, "shop")
        os.makedirs(self.site)
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        for name, value in (("FOLDER", data), ("FILE", os.path.join(data, "examples.jsonl"))):
            m = mock.patch.object(dataset, name, value)
            m.start()
            self.addCleanup(m.stop)
        # no box here: the copy is a folder of the test's own
        for m in (mock.patch.object(workspace, "sandbox_ok", return_value=(True, "")),
                  mock.patch.object(workspace, "sandbox_argv", side_effect=lambda argv, ws, cwd=None: list(argv))):
            m.start()
            self.addCleanup(m.stop)
        self.put("shop.py", CODE)
        self.put("tests/check.py", CHECK)
        self.git("init", "-q")
        self.save()
        self.id, _ = projects.start("The shop", "totals")
        projects.set_work(self.id, workspace=self.site, check_cmd="python3 -B tests/check.py")

    def git(self, *a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=self.site,
                              capture_output=True, text=True).stdout.strip()

    def put(self, name, text):
        os.makedirs(os.path.dirname(os.path.join(self.site, name)), exist_ok=True)
        with open(os.path.join(self.site, name), "w", encoding="utf-8") as f:
            f.write(text)

    def save(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "step")
        return self.git("rev-parse", "--short=12", "HEAD")

    def step(self, ok, commit=""):
        projects.add_step(self.id, "committed" if ok else "kept", commit_id=commit, check_ok=ok, check_line="",
                          trace=[{"think": "", "said": "", "calls": [{"name": "read_file", "args": "{}", "result": ""}] * 4}])

    def fixed(self):
        self.step(False)
        self.put("shop.py", CODE.replace("s -= p", "s += p").replace("RATE = 0.05", "RATE = 0.050")
                 .replace("y = x + 7\n", "y = x + 7  # seven\n"))
        self.step(True, self.save())

    def collect(self):
        ok, said = fixes.start(self.id)
        end = time.monotonic() + 120
        while fixes._state["project"] is not None and time.monotonic() < end:
            time.sleep(0.02)
        return ok, said

    def card(self):
        return fixes.summary(projects.get(self.id), projects.steps(self.id))

    def test_the_line_that_mattered_the_short_way(self):
        self.fixed()
        was = self.git("status", "--porcelain"), self.git("rev-parse", "HEAD"), self.git("stash", "list")
        self.assertEqual(self.card()["new"], 1)
        self.assertTrue(self.collect()[0])
        [e] = dataset.examples()
        self.assertEqual(dataset.state(e), "waiting")
        self.assertEqual((e["fix"]["lines"], e["fix"]["of"], e["fix"]["steps"], e["fix"]["calls"]), (1, 3, 2, 8))
        calls = [(c["function"]["name"], json.loads(c["function"]["arguments"])) for m in e["rounds"]
                 for c in m.get("tool_calls") or []]
        self.assertEqual([n for n, _a in calls], ["run_command", "search_files", "read_file", "edit_file", "run_command"])
        self.assertEqual((calls[3][1]["find"].strip(), calls[3][1]["replace"].strip()), ("s -= p", "s += p"))
        self.assertIn("total is wrong", e["messages"][-1]["content"])
        self.assertIn("total is wrong", e["rounds"][1]["content"])
        self.assertNotIn("total is wrong", e["rounds"][-1]["content"])
        self.assertIn("s += p", e["reply"])
        # about the project, not the copy; and neither is left behind or changed
        self.assertNotIn(".cache", json.dumps(e["rounds"]) + e["messages"][-1]["content"])
        self.assertEqual(was, (self.git("status", "--porcelain"), self.git("rev-parse", "HEAD"), self.git("stash", "list")))
        left = os.path.join(os.path.expanduser("~"), ".cache", "ai-voice", "fixes")
        self.assertFalse(os.path.isdir(left) and os.listdir(left))

    def test_the_prompt_is_a_work_steps(self):
        self.fixed()
        with mock.patch("llm.prompts._profile", side_effect=lambda private: "HIS PROFILE" if private else ""), \
                mock.patch("llm.prompts.build_memory_prompt", return_value="HIS MEMORIES"), \
                mock.patch("llm.prompts.history.get_summary", return_value="HIS CHATS"):
            self.collect()
        [e] = dataset.examples()
        self.assertNotIn("HIS ", json.dumps(e))

    def test_approved_it_goes_into_training(self):
        self.fixed()
        self.collect()
        [e] = dataset.examples()
        dataset.approve(e["id"])
        [e] = dataset.examples()
        self.assertTrue(export.labelled(e))

    def test_it_shows_on_the_pages(self):
        self.fixed()
        self.assertEqual(projects_web._project(projects.get(self.id), None)["collect"]["new"], 1)
        self.collect()
        row = dataset_web._row(dataset.examples()[0])
        self.assertEqual(row["fix"]["title"], "The shop")
        card = projects_web._project(projects.get(self.id), None)["collect"]
        self.assertEqual((card["new"], card["all"], card["running"]), (0, 1, False))
        self.assertIn("1 new example waiting", card["line"])

    def test_once_is_enough(self):
        self.fixed()
        self.collect()
        ok, why = self.collect()
        self.assertFalse(ok)
        self.assertIn("already", why)
        self.assertEqual(len(dataset.examples()), 1)

    def test_a_changed_test_is_not_a_fix(self):
        self.step(False)
        self.put("tests/check.py", "pass")
        self.put("shop.py", CODE.replace("RATE = 0.05", "RATE = 0.06"))
        self.step(True, self.save())
        self.collect()
        self.assertEqual(dataset.examples(), [])
        self.assertIn("only a test was changed", self.card()["line"])

    def test_a_new_file_is_written(self):
        self.put("shop.py", CODE.replace("s -= p", "s += p") + "\nimport names\n")
        self.save()
        self.step(False)
        self.put("names.py", "SHOP = 'x'\n")
        self.step(True, self.save())
        self.collect()
        [e] = dataset.examples()
        self.assertIn("write_file", [m["tool_calls"][0]["function"]["name"] for m in e["rounds"] if m.get("tool_calls")])

    def test_a_commit_that_is_gone(self):
        self.step(False)
        self.step(True, "0123456789ab")
        self.collect()
        self.assertEqual(dataset.examples(), [])
        self.assertIn("isn't in the project's git history", self.card()["line"])

    def test_stop(self):
        self.fixed()
        real = fixes._Fix._passes
        with mock.patch.object(fixes._Fix, "_passes", lambda f, whole=True: (fixes.stop(), real(f, whole))[1]):
            self.collect()
        self.assertEqual(dataset.examples(), [])
        self.assertIn("Stopped", self.card()["line"])
        self.assertEqual(self.card()["new"], 1)

    def say(self, line):
        """A command typed at the console, and what it printed (the job's own line at the end too)."""
        import commands
        import ui

        with mock.patch.object(ui, "add_message") as add:
            self.assertTrue(commands.handle(line), line)
            end = time.monotonic() + 120
            while fixes._state["project"] is not None and time.monotonic() < end:
                time.sleep(0.02)
            time.sleep(0.1)
        return "\n".join(c.args[1] for c in add.call_args_list)

    def test_all_of_it_from_the_console(self):
        self.fixed()
        self.assertIn("1 not collected yet, of 1 fix", self.say("/projects collect"))
        self.assertIn(f"/projects collect {self.id}", self.say(f"/projects show {self.id}"))
        said = self.say(f"/projects collect {self.id}")
        self.assertIn("looking at 1 fix", said)
        self.assertIn("1 new example waiting for you. /examples next", said)
        self.assertIn("already", self.say(f"/projects collect {self.id}"))
        [e] = dataset.examples()
        shown = self.say("/examples next")
        for part in ("The shop", "1 of the 3 changed lines", "called edit_file", "s += p", e["id"][:6]):
            self.assertIn(part, shown)
        self.assertIn(e["id"][:6], self.say("/examples list"))
        self.assertIn("You have tools", self.say(f"/examples prompt {e['id'][:6]}"))
        self.say(f"/examples edit {e['id'][:4]} It added the prices\nthe wrong way round.")
        self.assertEqual(dataset.examples()[0]["reply"], "It added the prices\nthe wrong way round.")
        self.assertIn("approved. 0 waiting", self.say("/examples approve"))
        self.assertEqual(dataset.state(dataset.examples()[0]), "approved")
        self.assertIn("/examples next first", self.say("/examples approve"))      # one approve, one example
        self.assertIn("No examples are waiting", self.say("/examples next"))
        for word, state in (("bad", "bad"), ("drop", "dropped"), ("approve", "approved")):
            self.say(f"/examples {word} {e['id']}")
            self.assertEqual(dataset.state(dataset.examples()[0]), state)
        self.say(f"/examples show {e['id'][:6]}")
        self.assertIn("/examples delete <id>", self.say("/examples delete"))
        self.assertEqual(len(dataset.examples()), 1)
        self.say(f"/examples delete {e['id'][:6]}")
        self.assertEqual(dataset.examples(), [])

    def test_the_console_says_what_it_didnt_do(self):
        self.assertIn("Nothing to collect", self.say("/projects collect"))
        self.assertIn("Nothing is being collected", self.say("/projects collect stop"))
        self.assertIn("No project 99", self.say("/projects collect 99"))
        self.assertIn("not started", self.say(f"/projects collect {self.id}"))
        self.assertIn("No example zzz", self.say("/examples approve zzz"))
        self.assertIn("/examples next", self.say("/examples what"))
        self.assertIn("0 waiting", self.say("/examples"))

    def test_nothing_to_collect(self):
        self.step(True, self.save())
        self.assertFalse(self.collect()[0])
        self.assertEqual(self.card()["all"], 0)


if __name__ == "__main__":
    unittest.main()
