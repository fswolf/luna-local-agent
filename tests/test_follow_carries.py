"""2026-12-01, fixing game.js's WASD keys: she read the file, worked out the
fix, then wrote "*grabs my tools~* Say no more; I'm going to update..." and
stopped. Sent back with only her reply and "read it again first", she read it
again and stopped at the same place, pass after pass. Now what she read goes
back with her, and a pass after one that ended in words again has to start
with a call."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from core import interrupts, turnctx  # noqa: E402
from llm import rounds as rounds_mod  # noqa: E402
from llm.second_look import _carried  # noqa: E402

STALL = "I found it~ *bites her lip as I grab my tools* Say no more; I'm going to update the input system."
SPEC = [{"type": "function", "function": {"name": n, "parameters": {}}} for n in ("read_file", "edit_file")]


def call(cid, name, **args):
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def asked(*calls):
    return {"role": "assistant", "content": "", "tool_calls": list(calls)}


def result(cid, name, text):
    return {"role": "tool", "tool_call_id": cid, "name": name, "content": text}


READ = [asked(call("a", "read_file", path="~/game/game.js")), result("a", "read_file", "const keys = {ArrowLeft:false};")]
EDIT = [asked(call("e", "edit_file", path="~/game/game.js", find="ArrowLeft:false", replace="ArrowLeft:false, a:false")),
        result("e", "edit_file", "Edited ~/game/game.js (1 lines changed)")]


class SentBack(unittest.TestCase):
    def run_turn(self, runs):
        """runs: (rounds, final) for her first go, then each pass she's sent back on.
        Returns each request's payload, as it was sent."""
        from llm import turns

        runs, sent = list(runs), []

        def tool_rounds(payload, model, on_text=None, on_sentence=None):
            sent.append(json.loads(json.dumps(payload)))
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
                mock.patch("llm.turns._tool_rounds", side_effect=tool_rounds), \
                mock.patch("llm.second_look._tool_rounds", side_effect=tool_rounds), \
                mock.patch("llm.turns._log_tool_call"), \
                mock.patch("tools.specs", lambda *x, **k: SPEC), mock.patch("tools.begin_turn"), \
                mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
                mock.patch("llm.turns._calibrate", lambda answer, *x: answer), \
                mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)), \
                mock.patch("llm.turns._record_thoughts"), mock.patch("core.history.add_message"), \
                mock.patch("core.history.save"), mock.patch("core.history.maybe_summarize"), \
                mock.patch("core.transcript.add"), mock.patch("training.dataset.note_turn"), \
                mock.patch("mind.longterm.extract_in_background"):
            import llm

            llm.ask("wasd doesn't work in my game", "fake", remember=True)
        return sent

    def test_what_she_read_goes_back_with_her(self):
        sent = self.run_turn([(READ, STALL), (EDIT, "Done: WASD moves you now.")])
        back = sent[1]["messages"]
        self.assertEqual(back[-4:-2], READ)                    # the read and what it showed
        self.assertEqual(back[-2], {"role": "assistant", "content": STALL})
        self.assertIn("(~/game/game.js) is above", back[-1]["content"])
        self.assertNotIn("read it again first", back[-1]["content"])
        self.assertNotIn("tool_choice", sent[1])               # the first send-back can still end in words
        self.assertIn("say in a sentence that you can't do that from here", back[-1]["content"])

    def test_sent_back_and_still_words_then_the_next_step_is_a_call(self):
        sent = self.run_turn([(READ, STALL),
                              (READ, "Say no more; I'm going to update the keys now~"),
                              (EDIT, "Done: WASD moves you now.")])
        self.assertEqual(len(sent), 3)
        self.assertEqual(sent[2].get("tool_choice"), "required")
        note = sent[2]["messages"][-1]["content"]
        self.assertIn("start with the tool call itself", note)
        self.assertNotIn("can't do that from here", note)
        # the read she was made to repeat goes back once
        msgs = sent[2]["messages"]
        after = msgs[max(i for i, m in enumerate(msgs) if m["role"] == "user" and "wasd" in str(m["content"])):]
        self.assertEqual([c["id"] for m in after if m.get("tool_calls") for c in m["tool_calls"]], ["a"])

    def test_the_first_go_is_never_forced(self):
        sent = self.run_turn([(READ, STALL), (EDIT, "Done.")])
        self.assertNotIn("tool_choice", sent[0])


class Carried(unittest.TestCase):
    def test_a_look_after_a_change_is_new_and_a_call_without_a_result_stays_out(self):
        chain = {"first": {"rounds": READ},
                 "passes": [{"rounds": READ + EDIT + READ + [asked(call("z", "edit_file", path="~/x"))]}]}
        ids = [c["id"] for m in _carried(chain) if m.get("tool_calls") for c in m["tool_calls"]]
        self.assertEqual(ids, ["a", "e", "a"])
        self.assertTrue(all(m["content"] == "" for m in _carried(chain) if m["role"] == "assistant"))


class OnlyTheFirstStep(unittest.TestCase):
    def rounds(self, answers):
        payload = {"model": "m", "messages": [{"role": "user", "content": "fix it"}], "tools": SPEC,
                   "tool_choice": "required"}
        seen = []

        def complete(p, narrator=None):
            seen.append(p.get("tool_choice"))
            out = answers.pop(0)
            if isinstance(out, Exception):
                raise out
            return out

        with mock.patch.object(rounds_mod, "_chat_completion", side_effect=complete), \
                mock.patch.object(rounds_mod.tools, "call", return_value="Edited"), \
                mock.patch.object(rounds_mod, "_log_tool_call"), \
                mock.patch.object(rounds_mod.tools, "refresh", return_value=None), \
                turnctx.begin(source=None), interrupts.using(kind="typed"):
            said = rounds_mod._tool_rounds(payload, "m")
        return said, seen

    def test_required_comes_off_after_the_first_round(self):
        said, seen = self.rounds([{"content": "", "tool_calls": [call("e", "edit_file", path="~/x")]},
                                  {"content": "Done."}])
        self.assertEqual((said, seen), ("Done.", ["required", None]))

    def test_a_server_that_wont_take_it_gets_the_pass_without_it(self):
        said, seen = self.rounds([RuntimeError("llama-server error: tool_choice not supported"),
                                  {"content": "Done."}])
        self.assertEqual((said, seen), ("Done.", ["required", None]))


if __name__ == "__main__":
    unittest.main()
