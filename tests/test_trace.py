"""llm/rounds.py trace: a project step as it was worked out, a round at a time."""
import unittest
from unittest import mock

from tests.offline import FAKE  # noqa: F401

from llm import rounds


class Trace(unittest.TestCase):
    def test_rounds_their_thinking_and_the_answer(self):
        raw = {"rounds": [
                   {"role": "assistant", "content": "", "tool_calls": [
                       {"id": "a", "function": {"name": "read_file", "arguments": '{"path": "game.js"}'}}]},
                   {"role": "tool", "tool_call_id": "a", "name": "read_file", "content": "const W = 800;"},
                   {"role": "assistant", "content": "Fixing the loop.", "tool_calls": [
                       {"id": "b", "function": {"name": "edit_file", "arguments": "{}"}}]},
                   {"role": "tool", "tool_call_id": "b", "name": "edit_file", "content": "Edited"}],
               "round_runs": [0, 2],
               "thinking": [{"text": "look at the loop first", "run": 0},
                            {"text": "now the accumulator", "run": 2},
                            {"text": "say what I did", "run": None}]}
        with mock.patch.object(rounds, "_last_raw", raw):
            out = rounds.trace("Made the loop fixed-step.")
        self.assertEqual([r["think"] for r in out], ["look at the loop first", "now the accumulator", "say what I did"])
        self.assertEqual(out[0]["calls"], [{"name": "read_file", "args": '{"path": "game.js"}',
                                            "result": "const W = 800;"}])
        self.assertEqual((out[1]["said"], out[1]["calls"][0]["result"]), ("Fixing the loop.", "Edited"))
        self.assertEqual((out[2]["said"], out[2]["calls"]), ("Made the loop fixed-step.", []))

    def test_long_text_is_cut(self):
        raw = {"rounds": [], "round_runs": [], "thinking": [{"text": "x" * 9000, "run": None}]}
        with mock.patch.object(rounds, "_last_raw", raw):
            out = rounds.trace("")
        self.assertEqual(len(out[0]["think"]), 3000)


if __name__ == "__main__":
    unittest.main()
