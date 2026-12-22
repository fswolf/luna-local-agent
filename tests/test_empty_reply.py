"""A reply with no words in it: what the screen says about it, and to whom.

A job (a project's work step in free time, a game turn) that ends after its
tool calls without a word was answered with "...sorry, I got tangled up
there. Say that again?" - said to nobody - and blamed on "it called tools 6
times" when it had used 9 of its 15 rounds.
"""
import unittest
from unittest import mock

from tests.offline import FAKE  # noqa: F401

from core import turnctx
from llm import rounds, turns


def _ask(source, job=None, max_rounds=None):
    shown = []
    with turnctx.begin(source=source, job=job, max_rounds=max_rounds), \
            mock.patch("llm.turns._adaptive_on", return_value=False), \
            mock.patch("llm.turns._tool_rounds", lambda *a, **k: ""), \
            mock.patch("tools.specs", lambda *x, **k: []), mock.patch("tools.begin_turn"), \
            mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
            mock.patch("llm.turns._calibrate", lambda answer, *x: answer), \
            mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)), \
            mock.patch("llm.turns._record_thoughts"), \
            mock.patch("llm.turns._why_empty", return_value="a reason"), \
            mock.patch("llm.turns._log_tool_call", side_effect=lambda name, result: shown.append(name)), \
            mock.patch("core.history.add_message"), mock.patch("core.history.save"), \
            mock.patch("core.history.maybe_summarize"), mock.patch("core.transcript.add"), \
            mock.patch("training.dataset.note_turn"), mock.patch("mind.longterm.extract_in_background"), \
            mock.patch("life.reminders.extract_in_background"):
        import llm
        answer = llm.ask("go on", "fake", context=[], remember=False, source=source)
    return answer, shown


class WhoItIsSaidTo(unittest.TestCase):
    def test_your_turn_gets_the_apology_and_the_reason(self):
        answer, shown = _ask(None)
        self.assertEqual(answer, turns.FALLBACK)
        self.assertIn("empty reply", shown)

    def test_a_job_gets_neither(self):
        answer, shown = _ask("job:project #5", job="project #5", max_rounds=15)
        self.assertEqual(answer, "")
        self.assertNotIn("empty reply", shown)


class TheReason(unittest.TestCase):
    def setUp(self):
        self.raw = {"deltas": 5, "content": 5, "reasoning": 0, "tool_rounds": 9, "called": set(),
                    "exchanges": [{"name": "edit_file"}, {"name": "update_project"}],
                    "ran_out": False, "round_limit": 15}
        p = mock.patch.object(rounds, "_last_raw", self.raw)
        p.start()
        self.addCleanup(p.stop)

    def test_stopping_after_its_calls_is_not_called_running_out(self):
        with turnctx.begin(source="job:x", job="x", max_rounds=15):
            why = rounds._why_empty()
        self.assertIn("made 2 tool calls, then stopped without a word", why)
        self.assertNotIn("rounds", why)

    def test_running_out_names_the_turns_own_limit(self):
        self.raw.update(ran_out=True, tool_rounds=15)
        with turnctx.begin(source="job:x", job="x", max_rounds=15):
            self.assertIn("all 15 tool rounds", rounds._why_empty())
            self.assertIn("its own round limit", rounds._why_empty())
        self.raw.update(round_limit=6, tool_rounds=6)
        with turnctx.begin(source=None):
            self.assertIn("all 6 tool rounds", rounds._why_empty())
            self.assertIn("raise tools.max_rounds", rounds._why_empty())

    def test_the_loop_records_running_out(self):
        calls = {"n": 0}

        def chat(payload, narrator):
            calls["n"] += 1
            return {"tool_calls": [{"id": str(calls["n"]), "function": {"name": "get_datetime", "arguments": "{}"}}]}

        payload = {"model": "m", "messages": [{"role": "user", "content": "hi"}],
                   "tools": [{"function": {"name": "get_datetime"}}]}
        raw = {"called": set(), "exchanges": [], "thinking": [], "tokens": []}
        with turnctx.begin(source="job:x", job="x", max_rounds=3), \
                mock.patch.object(rounds, "_last_raw", raw), \
                mock.patch.object(rounds, "_chat_completion", side_effect=chat), \
                mock.patch.object(rounds, "_force_prose", return_value=""), \
                mock.patch("tools.call", return_value="12:00"), mock.patch.object(rounds, "_log_tool_call"):
            rounds._tool_rounds(payload, "m", on_text=None, on_sentence=None)
        self.assertTrue(raw["ran_out"])
        self.assertEqual(raw["round_limit"], 3)


if __name__ == "__main__":
    unittest.main()
