"""The code tools (tools/code.py), the language-server client (core/lsp.py)
against a pretend server (tests/fake_lsp.py), and plans (mind/plan.py,
update_plan). Temporary folders only; no real language server."""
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
from core import lsp  # noqa: E402
from core import turnctx  # noqa: E402
from mind import plan  # noqa: E402
from mind import projects  # noqa: E402
from tools import code  # noqa: E402
from tools import files  # noqa: E402
from tools import introspect  # noqa: E402

FAKE_SERVER = (sys.executable, [os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_lsp.py")], {})


def _write(ws, rel, text):
    full = os.path.join(ws, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write(text)
    return full


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.project = {"id": 3, "title": "the tool", "workspace": self.ws, "status": "active", "plan": ""}
        self.in_project = True
        for p in (mock.patch.object(files, "HOME", os.path.dirname(self.ws)),
                  mock.patch.object(files, "_ask_read", lambda action, full: True),
                  mock.patch.object(projects, "projects",
                                    lambda *a, **k: [self.project] if self.in_project else []),
                  mock.patch.object(lsp, "find_server", lambda *a, **k: None)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lsp.stop_all)


class WithoutAServer(Base):
    def setUp(self):
        super().setUp()
        _write(self.ws, "app.py", "MAX = 3\n\nclass Shop:\n    def buy(self, item, *more, **kw):\n        return item\n\n"
                                  "def open_shop():\n    return Shop().buy(1)\n")
        _write(self.ws, "web/site.js", "export function render(page) {\n  return page\n}\n"
                                       "const helper = (x) => x\nclass View {\n  draw(ctx) {\n    render(1)\n  }\n}\n")
        _write(self.ws, "store.php", "<?php\nclass Cart {\n  public function add($x) { return $x; }\n}\n")
        _write(self.ws, "node_modules/lib/skip.js", "function render() {}\n")

    def test_outline_of_a_file(self):
        out = code._code_outline(os.path.join(self.ws, "app.py"))
        self.assertIn("1  constant MAX", out)
        self.assertIn("3  class Shop", out)
        self.assertIn("4    method buy(self, item, *more, **kw)", out)
        self.assertIn("7  function open_shop()", out)
        self.assertIn("Python's parser", out)

    def test_outline_of_a_folder_skips_installed_code(self):
        out = code._code_outline(self.ws)
        self.assertIn("function render", out)
        self.assertIn("class Cart", out)
        self.assertNotIn("skip.js", out)

    def test_definition_and_uses_from_the_files(self):
        self.assertIn("app.py:4  method", code._find_definition("buy", self.ws))
        self.assertIn("site.js:1  function", code._find_definition("Shop.render", self.ws))   # a dotted name works
        uses = code._find_references("render", self.ws)
        self.assertIn("site.js:1", uses)
        self.assertIn("site.js:7", uses)
        self.assertIn("no language server", uses)
        self.assertNotIn("skip.js", uses)
        self.assertIn("doesn't appear", code._find_references("nothing_here", self.ws))
        self.assertIn("Give the name alone", code._find_definition("a b", self.ws))

    def test_check_without_a_server(self):
        bad = _write(self.ws, "bad.py", "def f(:\n")
        self.assertIn("bad.py", code._check_code(bad))
        self.assertIn("No errors", code._check_code(os.path.join(self.ws, "app.py")))
        self.assertIn("is a folder", code._check_code(self.ws))

    def test_the_deny_list_holds(self):
        self.assertTrue(code._code_outline("/etc/passwd").startswith("Refused"))
        _write(self.ws, ".ssh/id_rsa.py", "def secret(): pass\n")
        with mock.patch.object(files, "HOME", self.ws):
            self.assertTrue(code._code_outline(os.path.join(self.ws, ".ssh", "id_rsa.py")).startswith("Refused"))

    def test_asks_when_reading_is_asked(self):
        with mock.patch.object(files, "_ask_read", lambda action, full: False):
            self.assertIn("didn't allow", code._code_outline(self.ws))

    def test_patterns_for_other_languages(self):
        rs = _write(self.ws, "lib.rs", "pub struct Point {}\nimpl Point {\n    pub fn len(&self) -> f32 { 0.0 }\n}\n")
        gd = _write(self.ws, "player.gd", "class_name Player\nsignal hit\nfunc jump():\n\tpass\n")
        with mock.patch.object(code.shutil, "which", lambda name: None):          # no ctags
            self.assertIn("struct Point", code._code_outline(rs))
            self.assertIn("function len", code._code_outline(rs))
            out = code._code_outline(gd)
            self.assertIn("class Player", out)
            self.assertIn("signal hit", out)
            self.assertIn("function jump", out)


class WithAServer(Base):
    def setUp(self):
        super().setUp()
        self.a = _write(self.ws, "a.py", "def greet(who):\n    return who\n")
        self.b = _write(self.ws, "b.py", "import os\nfrom a import greet\ngreet('x')\nnope\n")
        p = mock.patch.object(lsp, "find_server", lambda lang, root="": FAKE_SERVER if lang == "python" else None)
        p.start()
        self.addCleanup(p.stop)

    def test_answers_from_the_server(self):
        self.assertIn("a.py:1  function", code._find_definition("greet", self.ws))
        uses = code._find_references("greet", self.ws)
        self.assertIn("a.py:1", uses)
        self.assertIn("b.py:3", uses)
        self.assertIn("from the language server", uses)
        out = code._code_outline(self.a)
        self.assertIn("function greet", out)
        self.assertNotIn("who", out)                       # parameters left out of an outline
        checked = code._check_code(self.b)                 # the server asked for its configuration first
        self.assertIn("line 4:1 error: nope is not defined (fake)", checked)
        self.assertIn("warning: unused import", checked)
        self.assertEqual(len(lsp._servers), 1)             # one server for the folder, kept

    def test_the_files_when_the_server_knows_nothing(self):
        _write(self.ws, "c.py", "class Helper:\n    pass\n")
        out = code._find_definition("Helper", self.ws)          # the fake server only knows greet
        self.assertIn("c.py:1  class", out)
        self.assertIn("the language server found none, so reading the files", out)
        uses = code._find_references("Helper", self.ws)
        self.assertIn("the language server doesn't know the name", uses)
        self.assertIn("class Helper", code._code_outline(os.path.join(self.ws, "c.py")))

    def test_uris_round_trip(self):
        odd = os.path.join(self.ws, "a folder", "ünï cödé.py")
        self.assertEqual(lsp.path_of(lsp.uri(odd)), odd)
        self.assertEqual(lsp.path_of("https://example.com/x"), "")

    def test_only_in_a_projects_folder(self):
        self.in_project = False
        self.assertIn("no language server", code._find_references("greet", self.ws))
        self.assertEqual(lsp._servers, {})

    def test_a_write_in_a_coding_turn_comes_back_with_its_errors(self):
        from mind import coding

        with turnctx.begin(source="typed"), mock.patch.object(coding, "checkpoint", return_value=""):
            args = {"path": self.b}
            coding.before_call("edit_file", args)
            said = coding.after_call("edit_file", args, "Edited ~/b.py (1 lines changed)")
        self.assertIn("The language server sees 1 error in it now", said)
        self.assertIn("nope is not defined", said)
        self.assertNotIn("unused import", said)            # errors only, after a write

    def test_a_server_that_wont_start(self):
        with mock.patch.object(lsp, "find_server", lambda *a, **k: ("/no/such/server", [], {})):
            with self.assertRaises(lsp.Unavailable):
                lsp.server_for(self.a, self.ws)
            with self.assertRaises(lsp.Unavailable) as again:             # not tried again straight away
                lsp.server_for(self.a, self.ws)
            self.assertIn("a moment ago", str(again.exception))
        lsp._failed.clear()

    def test_a_missing_file_is_unavailable_not_a_crash(self):
        with self.assertRaises(lsp.Unavailable):
            lsp.diagnose(os.path.join(self.ws, "gone.py"), self.ws)


class Finding(unittest.TestCase):
    def test_typescript_needs_something_to_drive(self):
        tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        tls = _write(tmp, "bin/typescript-language-server", "")
        os.chmod(tls, 0o755)
        with mock.patch.dict(os.environ, {"PATH": os.path.join(tmp, "bin")}), \
                mock.patch.object(lsp, "_extra_bins", lambda: []):
            self.assertIsNone(lsp.find_server("typescript", tmp))          # no tsserver anywhere
            server = _write(tmp, "node_modules/typescript/lib/tsserver.js", "")
            found = lsp.find_server("typescript", tmp)
            self.assertEqual(found[2], {"tsserver": {"path": server}})

    def test_language_of(self):
        self.assertEqual(lsp.language_of("x/y.TSX"), "typescript")
        self.assertEqual(lsp.language_of("a.txt"), "")


class Plans(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.rows = {5: {"id": 5, "title": "site", "plan": "", "workspace": "", "status": "active"}}

        def set_work(pid, **fields):
            if pid not in self.rows:
                return False
            self.rows[pid].update(fields)
            return True

        self.shown = []
        for p in (mock.patch.object(config, "AGENT_DIR", self.tmp),
                  mock.patch.object(projects, "get", lambda pid: self.rows.get(int(pid))),
                  mock.patch.object(projects, "set_work", set_work),
                  mock.patch.object(projects, "find", lambda ref: self.rows.get(int(str(ref).lstrip("#")))),
                  mock.patch.object(introspect, "_show", self.shown.append)):
            p.start()
            self.addCleanup(p.stop)

    def test_clean(self):
        self.assertEqual(plan.clean("- [ ] one\n\n* two"), [{"text": "one", "done": False}, {"text": "two", "done": False}])
        with self.assertRaises(plan.Bad):
            plan.clean([])
        with self.assertRaises(plan.Bad):
            plan.clean([str(i) for i in range(plan.MAX_STEPS + 1)])

    def test_the_chats_plan(self):
        with turnctx.begin(source="typed"):
            said = introspect._update_plan(steps=["read the code", "fix it", "test it"])
            self.assertIn("0/3 done. Next: step 1, read the code", said)
            self.assertIn("[ ] 1. read the code", self.shown[-1])
            said = introspect._update_plan(done=[1, "2"])
            self.assertIn("Next: step 3, test it", said)
            self.assertIn("[x] 2. fix it", self.shown[-1])
            self.assertIn("Next: step 3", plan.prompt_block())
            self.assertIn("no step 9", introspect._update_plan(done=[9]))
            introspect._update_plan(done=[3])
        self.assertEqual(plan.prompt_block(), "")                     # finished: out of the prompt
        with open(os.path.join(self.tmp, "plan.json")) as f:
            self.assertEqual(len(json.load(f)["steps"]), 3)

    def test_a_stale_plan_leaves_the_prompt(self):
        plan.update(steps=["a", "b"])
        old = os.path.getmtime(os.path.join(self.tmp, "plan.json")) - (plan.STALE_HOURS + 1) * 3600
        os.utime(os.path.join(self.tmp, "plan.json"), (old, old))
        self.assertEqual(plan.prompt_block(), "")

    def test_a_projects_plan(self):
        with turnctx.begin(source="typed"):
            said = introspect._update_plan(steps=["one", "two"], project="5")
        self.assertIn("project #5", said)
        self.assertEqual(plan.get(5)[0]["text"], "one")
        self.assertEqual(plan.get(), [])                              # not the chat's

    def test_the_coding_turns_project_by_default(self):
        with turnctx.begin(source="typed") as turn:
            turn.coding = {5: {"ws": "/x", "title": "site", "told": True, "changed": False, "checkpoint": "", "checks": 0}}
            introspect._update_plan(steps=["x"])
        self.assertTrue(plan.get(5))
        self.assertEqual(plan.get(), [])

    def test_a_work_step_uses_its_own_project(self):
        with turnctx.begin(source="job:project #5", private=False, workspace="/x", project_id=5):
            introspect._update_plan(steps=["x", "y"], done=[1])
        self.assertEqual([s["done"] for s in plan.get(5)], [True, False])

    def test_not_on_someone_elses_turn(self):
        with turnctx.begin(source="discord", private=False):
            self.assertIn("Not available", introspect._update_plan(steps=["x"]))


class InThePrompt(unittest.TestCase):
    def test_a_projects_plan_rides_with_it(self):
        p = {"id": 2, "title": "site", "goal": "", "status": "active", "updated": "2026-12-21T10:00:00",
             "workspace": "", "check_cmd": "", "check_ok": None, "steps_left": 0, "next": "",
             "plan": json.dumps([{"text": "write it", "done": True}, {"text": "test it", "done": False}])}
        with mock.patch.object(projects, "entries", lambda *a, **k: []):
            out = projects.render(p)
        self.assertIn("plan (1/2 done)", out)
        self.assertIn("[x] 1. write it", out)
        self.assertIn("Next: step 2, test it", out)
        p["plan"] = json.dumps([{"text": "a", "done": True}])
        with mock.patch.object(projects, "entries", lambda *a, **k: []):
            self.assertNotIn("plan", projects.render(p))                 # a finished one doesn't


class ProjectsPage(unittest.TestCase):
    def test_tick_and_clear(self):
        from web import projects_web

        rows = {4: {"id": 4, "plan": json.dumps([{"text": "a", "done": False}, {"text": "b", "done": False}])}}

        def set_work(pid, **fields):
            rows[pid].update(fields)
            return True

        with mock.patch.object(projects, "get", lambda pid: rows.get(int(pid))), \
                mock.patch.object(projects, "set_work", set_work), \
                mock.patch.object(projects, "find", lambda ref: rows.get(int(ref))):
            ok, said = projects_web._act({"action": "plan_tick", "id": 4, "n": 2})
            self.assertTrue(ok, said)
            self.assertEqual([s["done"] for s in plan.get(4)], [False, True])
            projects_web._act({"action": "plan_tick", "id": 4, "n": 2})
            self.assertEqual([s["done"] for s in plan.get(4)], [False, False])
            self.assertFalse(projects_web._act({"action": "plan_tick", "id": 4, "n": 7})[0])
            projects_web._act({"action": "plan_clear", "id": 4})
            self.assertEqual(plan.get(4), [])


if __name__ == "__main__":
    unittest.main()
