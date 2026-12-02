"""2026-12-02, reading the thought log: the context bar said ~12k where
self_status said ~21k (the bar was measured before the tools were added to
the request), and "did date math" flagged her for quoting "Last reflected
on mistakes 5 hours ago" back from self_status."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from mind import thoughtlog  # noqa: E402


class DateMath(unittest.TestCase):
    def flags(self, thinking, results=(), seen=""):
        return [f for f in thoughtlog.review(thinking, "ok", [], results, seen=seen) if f.startswith("did date math")]

    def test_reading_a_duration_isnt_working_one_out(self):
        self.assertEqual(self.flags("- Last reflected on mistakes 5 hours ago. Mood happy.",
                                    results=["Last reflected on mistakes 5 hours ago."]), [])
        self.assertEqual(self.flags("He said last time was 38 minutes ago.", seen="Last time (38 minutes ago): ..."), [])
        self.assertEqual(self.flags("So it is today, and I feel good."), [])

    def test_working_one_out_still_is(self):
        self.assertTrue(self.flags("The 3rd plus 4 days, so it's Thursday."))
        self.assertTrue(self.flags("That was 3 days ago, I think.", results=["nothing about days"]))


class ContextBar(unittest.TestCase):
    def test_measured_with_the_tools_in(self):
        from core import turnctx
        from llm import session, turns

        seen = {}
        spec = [{"type": "function", "function": {"name": "read_file", "description": "x" * 4000, "parameters": {}}}]

        def emit(kind, **ev):
            if kind == "context":
                seen.update(ev)

        def rounds(payload, model, on_text=None, on_sentence=None):
            seen["sent"] = turns.lmstudio.estimate_tokens(payload)
            turns._last_raw["exchanges"] = []
            return "hi"

        with turnctx.begin(source="typed"), mock.patch.object(session, "_tools_supported", True), \
                mock.patch("config.TOOLS_ROLEPLAY", False, create=True), \
                mock.patch("llm.turns.livefeed.emit", side_effect=emit), \
                mock.patch("llm.turns._adaptive_on", return_value=False), \
                mock.patch("llm.turns._tool_rounds", side_effect=rounds), mock.patch("llm.turns._log_tool_call"), \
                mock.patch("tools.specs", lambda *x, **k: spec), mock.patch("tools.begin_turn"), \
                mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
                mock.patch("llm.turns._calibrate", lambda answer, *x: answer), \
                mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)), \
                mock.patch("llm.turns._record_thoughts"), mock.patch("core.history.add_message"), \
                mock.patch("core.history.save"), mock.patch("core.history.maybe_summarize"), \
                mock.patch("core.transcript.add"), mock.patch("training.dataset.note_turn"), \
                mock.patch("mind.longterm.extract_in_background"):
            import llm

            llm.ask("hello", "fake", remember=True)
        self.assertGreaterEqual(seen["used"], seen["sent"] - 5)       # the tools' 4,000 characters are in it

    def test_self_status_says_what_the_bar_says(self):
        from tools import introspect
        from web import livefeed

        with mock.patch.object(livefeed, "last", return_value={"used": 11900, "window": 32768}), \
                mock.patch.object(introspect, "_private", return_value=True), \
                mock.patch("llm.prompt_budget", side_effect=AssertionError("not when a turn was measured")):
            out = introspect._self_status()
        self.assertIn("11,900 tokens of a 32,768-token context window (36% full)", out)


if __name__ == "__main__":
    unittest.main()
