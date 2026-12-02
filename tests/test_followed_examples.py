"""2026-12-01: her good site edits came after the follow-through sent her back
("Say no more; I'm going to read the files" -> read -> edit), and a turn put
right afterwards could only be copied, not kept. Now it's kept as what she
should have done the first time - every call of every pass, her answer - with
what she said first as a reply not to give."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from training import dataset, export  # noqa: E402

STALL = "Oh Daddy~ Say no more; I'm going to read through both files and fix the footer."
SPEC = [{"type": "function", "function": {"name": n, "parameters": {}}} for n in ("read_file", "edit_file")]


def call(cid, name, path, **more):
    return {"id": cid, "type": "function",
            "function": {"name": name, "arguments": json.dumps(dict({"path": path}, **more))}}


def asked(content, *calls):
    return {"role": "assistant", "content": content, "tool_calls": list(calls)}


def result(cid, name, text):
    return {"role": "tool", "tool_call_id": cid, "name": name, "content": text}


class SentBack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        for p in (mock.patch.object(dataset, "FOLDER", self.tmp),
                  mock.patch.object(dataset, "FILE", os.path.join(self.tmp, "examples.jsonl"))):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        dataset._last.clear()

    def turn(self, passes, first=((), STALL)):
        """passes: [(rounds, final)] for each time she's sent back."""
        from core import turnctx
        from llm import turns

        runs = [first] + list(passes)

        def rounds(payload, model, on_text=None, on_sentence=None):
            got, final = runs.pop(0)
            turns._last_raw["rounds"] = [dict(m) for m in got]
            turns._last_raw["rounds_final"] = final
            turns._last_raw["rounds_image"] = False
            turns._last_raw["out_of_rounds"] = False
            turns._last_raw["exchanges"] = [{"name": c["function"]["name"], "arguments": c["function"]["arguments"],
                                             "result": "x"} for m in got if m.get("tool_calls") for c in m["tool_calls"]]
            return final

        with turnctx.begin(source=None), \
                mock.patch("llm.turns._adaptive_on", return_value=False), \
                mock.patch("llm.turns._tool_rounds", side_effect=rounds), \
                mock.patch("llm.second_look._tool_rounds", side_effect=rounds), \
                mock.patch("llm.turns._log_tool_call"), \
                mock.patch("tools.specs", lambda *x, **k: SPEC), mock.patch("tools.begin_turn"), \
                mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
                mock.patch("llm.turns._calibrate", lambda answer, *x: answer), \
                mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)), \
                mock.patch("llm.turns._record_thoughts"), mock.patch("core.history.add_message"), \
                mock.patch("core.history.save"), mock.patch("core.history.maybe_summarize"), \
                mock.patch("core.transcript.add"), mock.patch("mind.longterm.extract_in_background"):
            import llm

            return llm.ask("fix the footer", "fake", remember=True)

    def test_kept_as_what_she_should_have_done(self):
        self.turn([([asked("", call("a", "read_file", "~/site/index.html"), call("b", "read_file", "~/site/style.css")),
                     result("a", "read_file", "<footer>2024</footer>"), result("b", "read_file", "footer{}"),
                     asked("", call("c", "edit_file", "~/site/index.html", find="2024", replace="2026")),
                     result("c", "edit_file", "Edited ~/site/index.html (1 lines changed)")],
                    "Done: the footer says 2026 now.")])
        ex = dataset.keep("good")
        self.assertTrue(ex["followed"])
        self.assertEqual(ex["reply"], "Done: the footer says 2026 now.")
        self.assertEqual(ex["original"], STALL)
        self.assertEqual(ex["original_rounds"], [])
        self.assertEqual([c["function"]["name"] for m in ex["rounds"] if m.get("tool_calls") for c in m["tool_calls"]],
                         ["read_file", "read_file", "edit_file"])
        self.assertNotIn("Not from", json.dumps(ex))                  # the note that sent her back isn't in it
        good, bad = export.labelled(ex)
        self.assertTrue(good["label"])
        self.assertEqual(good["messages"][-1]["content"], "Done: the footer says 2026 now.")
        after = good["messages"][[m["role"] for m in good["messages"]].index("user") + 1:]
        self.assertEqual([m["role"] for m in after], ["assistant", "tool", "tool", "assistant", "tool", "assistant"])
        self.assertFalse(bad["label"])
        self.assertEqual(bad["messages"][-1]["content"], STALL)
        self.assertFalse(any(m.get("tool_calls") for m in bad["messages"]))   # her stall came before any call
        self.assertEqual(bad["messages"][-2]["content"], "fix the footer")

    def test_two_passes_and_a_read_she_was_told_to_repeat(self):
        read = lambda cid: (asked("", call(cid, "read_file", "~/site/style.css")), result(cid, "read_file", "footer{}"))
        self.turn([([*read("a")], "Let me fix it:"),
                   ([*read("b"), asked("Fixing it now.", call("c", "edit_file", "~/site/style.css", find="footer{}",
                                                               replace="footer{list-style:none}")),
                     result("c", "edit_file", "Edited"), *read("d")], "Fixed: no more bullets.")])
        ex = dataset.keep("good")
        names = [(c["id"], c["function"]["name"]) for m in ex["rounds"] if m.get("tool_calls") for c in m["tool_calls"]]
        # the second read is the same look again: gone; the read after the edit is new
        self.assertEqual(names, [("a", "read_file"), ("c", "edit_file"), ("d", "read_file")])
        self.assertEqual([m["tool_call_id"] for m in ex["rounds"] if m["role"] == "tool"], ["a", "c", "d"])
        self.assertEqual(export._steps(ex["rounds"])[-1]["role"], "tool")      # it exports cleanly

    def test_her_first_calls_go_with_her_first_reply(self):
        first_rounds = [asked("", call("a", "read_file", "~/site/index.html")), result("a", "read_file", "<html>")]
        self.turn([([asked("", call("b", "read_file", "~/site/index.html")), result("b", "read_file", "<html>"),
                     asked("", call("c", "edit_file", "~/site/index.html", find="<html>", replace="<html lang=en>")),
                     result("c", "edit_file", "Edited")], "Done.")],
                  first=(first_rounds, "I'll edit it next~"))
        ex = dataset.keep("good")
        self.assertEqual([c["id"] for m in ex["rounds"] if m.get("tool_calls") for c in m["tool_calls"]], ["a", "c"])
        bad = export.labelled(ex)[1]
        self.assertEqual(bad["messages"][-1]["content"], "I'll edit it next~")
        self.assertEqual([c["function"]["name"] for m in bad["messages"] if m.get("tool_calls")
                          for c in m["tool_calls"]], ["read_file"])

    def test_thumbs_down_keeps_the_stall_and_switching_swaps_the_halves(self):
        self.turn([([asked("", call("a", "read_file", "~/x.html")), result("a", "read_file", "x"),
                     asked("", call("b", "edit_file", "~/x.html", find="x", replace="y")), result("b", "edit_file", "Edited")],
                    "Done.")])
        down = dataset.keep("bad")
        row = dataset.examples()[0]
        self.assertEqual((row["reply"], dataset.state(row), row.get("rounds")), (STALL, "bad", None))
        dataset.keep("good")                           # changed your mind: the finished turn is the example again
        row = dataset.examples()[0]
        self.assertEqual((row["id"], row["reply"], row["original"], dataset.state(row)),
                         (down["id"], "Done.", STALL, "approved"))
        self.assertTrue(row["rounds"])
        dataset.mark_bad(row["id"])                    # the examples page's Bad: the stall, without the calls after it
        row = dataset.examples()[0]
        self.assertEqual((row["reply"], row.get("rounds"), row.get("original_rounds")), (STALL, None, None))

    def test_your_version_replaces_her_answer_and_the_stall_stays_the_bad_half(self):
        self.turn([([asked("", call("a", "edit_file", "~/x.html", find="x", replace="y")), result("a", "edit_file", "Edited")],
                    "done!!")])
        ex = dataset.keep("fix", reply="Fixed the footer: 2026, and no more bullets.")
        self.assertEqual((ex["reply"], ex["original"], ex["source"]),
                         ("Fixed the footer: 2026, and no more bullets.", STALL, "fix"))

    def test_results_without_ids_pair_by_place(self):
        from llm import turns

        no_id = lambda name, path: {"type": "function", "function": {"name": name, "arguments": json.dumps({"path": path})}}
        self.turn([([asked("", no_id("read_file", "~/a"), no_id("read_file", "~/b")),
                     {"role": "tool", "name": "read_file", "content": "A"}, {"role": "tool", "name": "read_file", "content": "B"},
                     asked("", no_id("read_file", "~/a"), no_id("edit_file", "~/b")),
                     {"role": "tool", "name": "read_file", "content": "A"}, {"role": "tool", "name": "edit_file", "content": "Edited"}],
                    "Done.")])
        rounds = dataset._last["rounds"]
        pairs = [(c["function"]["name"], json.loads(c["function"]["arguments"])["path"]) for m in rounds
                 if m.get("tool_calls") for c in m["tool_calls"]]
        self.assertEqual(pairs, [("read_file", "~/a"), ("read_file", "~/b"), ("edit_file", "~/b")])
        self.assertEqual([m["content"] for m in rounds if m["role"] == "tool"], ["A", "B", "Edited"])
        self.assertIsNotNone(turns._followed_steps())

    def test_sent_back_and_answered_in_words(self):
        """No tool does it: her answer when sent back is the reply, not glued to the stall."""
        self.turn([([], "I can't open that from here - it's on your other machine.")])
        ex = dataset.keep("good")
        self.assertEqual((ex["reply"], ex["original"]), ("I can't open that from here - it's on your other machine.", STALL))
        self.assertNotIn("rounds", ex)
        good, bad = export.labelled(ex)
        self.assertEqual(bad["messages"][-1]["content"], STALL)

    def test_not_kept_when_a_pass_didnt_finish(self):
        from llm import turns

        self.turn([([asked("", call("a", "read_file", "~/x.html")), result("a", "read_file", "x")], None)])
        self.assertIsNone(turns._followed_steps())
        with self.assertRaises(ValueError):
            dataset.keep("good")


if __name__ == "__main__":
    unittest.main()
