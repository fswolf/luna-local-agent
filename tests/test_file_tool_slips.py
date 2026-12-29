"""2026-12-01, editing her site: edit_file answered every call with "missing a
required argument: 'line'" (the tool was registered on a helper, _squash,
after a comment block landed between @tool and the function); and stopping
her mid-write ran write_file on half its arguments ("not valid JSON")."""
import inspect
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import tools  # noqa: E402
from core import interrupts  # noqa: E402
from llm import rounds  # noqa: E402
from tools import files  # noqa: E402


class EveryTool(unittest.TestCase):
    def test_its_schema_fits_its_function(self):
        """Each tool's declared arguments are what its function takes: a
        decorator on the wrong function shows up here, not in her chat."""
        for name, entry in tools._REGISTRY.items():
            spec = entry.get("spec") or {}
            params = ((spec.get("function") or spec).get("parameters") or {})
            props = set((params.get("properties") or {}).keys())
            required = list(params.get("required") or ())
            try:
                sig = inspect.signature(entry["run"])
            except (TypeError, ValueError):
                continue
            if any(p.kind == p.VAR_KEYWORD for p in sig.parameters.values()):
                continue
            try:
                sig.bind(**{k: None for k in required})
            except TypeError as e:
                self.fail(f"{name}: its required arguments don't fit {entry['run'].__name__}{sig}: {e}")
            self.assertFalse(props - set(sig.parameters), f"{name}: {entry['run'].__name__} doesn't take {props - set(sig.parameters)}")


class Files(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        os.makedirs(os.path.join(self.home, "site"))
        with open(os.path.join(self.home, "site", "index.html"), "w") as f:
            f.write("<h1>Hi</h1>\n<!-- more -->\n")
        self.p = [mock.patch.object(files, "HOME", self.home),
                  mock.patch.object(files, "_ask", return_value=True),
                  mock.patch.object(files, "_ask_read", return_value=True)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_edit_file_through_the_tool_call(self):
        out = tools.call("edit_file", {"path": os.path.join(self.home, "site", "index.html"),
                                       "find": "<!-- more -->", "replace": "<section>tools</section>"})
        self.assertIn("Edited", out)
        with open(os.path.join(self.home, "site", "index.html")) as f:
            self.assertIn("<section>tools</section>", f.read())


class StoppedMidCall(unittest.TestCase):
    def test_a_call_cut_off_by_a_stop_never_runs(self):
        cut = {"id": "c1", "type": "function",
               "function": {"name": "write_file", "arguments": '{"path":"~/x.html","content":"<!DOCTYPE html>\\n<ht'}}
        payload = {"model": "m", "messages": [{"role": "user", "content": "make a site"}],
                   "tools": [{"type": "function", "function": {"name": "write_file"}}]}

        def answer(payload, narrator=None):
            interrupts.current().generating.set()           # HOME pressed while she wrote it
            return {"content": "", "tool_calls": [cut]}

        logged = []
        with mock.patch.object(rounds, "_chat_completion", side_effect=answer), \
                mock.patch.object(rounds.tools, "call") as call, \
                mock.patch.object(rounds, "_log_tool_call", side_effect=lambda n, r: logged.append((n, r))):
            with interrupts.using(kind="typed"):
                said = rounds._tool_rounds(payload, "m")
        call.assert_not_called()
        self.assertEqual(said, "")
        self.assertEqual(logged, [("write_file", "not run - you stopped it while the call was still being written")])


if __name__ == "__main__":
    unittest.main()
