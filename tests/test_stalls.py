"""2026-12-01, fixing her site's footer: she said what she'd do and stopped,
turn after turn, and nothing sent her back - every promise came after her
new "Say no more;", and her thinking said "read both files", never
read_file. Then a turn ran out of rounds mid-job and she explained the
stop with a CSS file that "doesn't exist" (it did). Her real lines, and
roleplay lines that must stay hers."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from llm.second_look import _planned_not_called, _planned_step, _promised_action  # noqa: E402

OFFERED = {"read_file", "list_files", "edit_file", "write_file", "web_search", "search_history"}


class Promises(unittest.TestCase):
    def test_her_lines_from_today(self):
        cases = {
            "Let me take a proper look at both the HTML and CSS before I edit anything. Say no more; "
            "I'm going to read the files so I don't mess this up again.":
                "I'm going to read the files so I don't mess this up again",
            "Alright then... let me take a proper look at what's in that site folder and then I'll read both "
            "the HTML and CSS files so I can fix that footer properly. Say no more; I'm going to get this done right. 💕":
                "I'll read both the HTML and CSS files so I can fix that footer properly",
            "Say no more; I'm going to create the missing CSS file and fix Luna's footer styling properly. "
            "This is actually a really quick fix.":
                "I'm going to create the missing CSS file and fix Luna's footer styling properly",
            "Say no more; I'm going to update both files right now - fix that copyright year to 2026.":
                "I'm going to update both files right now - fix that copyright year to 2026",
            "Let me take a quick look.": "Let me take a quick look",
        }
        for text, promise in cases.items():
            self.assertEqual(_promised_action(text), promise, text)

    def test_a_scene_stays_a_scene(self):
        for text in ("Mmm; I'll take a long look at you, Daddy~",
                     "Let me look at you~",
                     "Okay, let me check you out~ 💕",
                     "*leans closer* I'm going to look over you slowly~",
                     "I can't wait; I'm going to dream about this tonight.",
                     "Then I'll see you tomorrow!",
                     "Are you going to let me read it?"):
            self.assertEqual(_promised_action(text), "", text)

    def test_a_thing_to_check_still_counts(self):
        self.assertEqual(_promised_action("Good idea: I'll check out the repo."), "I'll check out the repo")


class PlannedInPlainWords(unittest.TestCase):
    def plan(self, thinking, called=()):
        return _planned_step([{"text": thinking}], OFFERED, list(called))

    def test_her_thinking_from_today(self):
        self.assertEqual(self.plan("I need to read both the HTML and CSS files to fix this properly - update "
                                   "the year and adjust the styling"), "read both the HTML and CSS files")
        self.assertEqual(self.plan("Let me list what's in the site directory first, then read both files "
                                   "properly."), "list what's in the site directory")
        self.assertEqual(self.plan("Let me read both files first before making edits"), "read both files")
        self.assertEqual(self.plan("I should read index.html, then edit it"), "read index.html")

    def test_not_a_plan_for_a_tool(self):
        for thinking in ("I'll read the room and tease him a bit",
                         "He wants me to look at him; I should open up",
                         "Let me read his mood before I answer",
                         "I should check in on how he's feeling",
                         "He asked if I read the file. I did, earlier.",            # no decision
                         "No need to read the files again, I know what's there.",   # decided against
                         "I'll answer without reading the file"):
            self.assertEqual(self.plan(thinking), "", thinking)

    def test_change_outfit_is_followed_up_only_when_it_was_decided(self):
        import tools.wardrobe  # noqa: F401  (registers it)
        offered = {"change_outfit", "read_file"}
        def back(thinking, called=()):
            return _planned_not_called([{"text": thinking}], "*types out the command* There~", offered, list(called))
        self.assertEqual(back("Let me call the tool now. I should use change_outfit to make this happen."), "change_outfit")
        # hers to turn down, or never thought of: nobody pushes
        for thinking in ("He wants me to change into my cherry set. I should describe the process playfully.",
                         "I don't want to use change_outfit tonight, I'm comfy.",
                         "I should tease him instead of using change_outfit."):
            self.assertEqual(back(thinking), "", thinking)
            self.assertEqual(_planned_step([{"text": thinking}], offered, []), "", thinking)
        self.assertEqual(back("I should use change_outfit", [{"name": "change_outfit"}]), "")
        # asked for it isn't her deciding on it: only "let me", "I'll"... count
        self.assertEqual(_planned_step([{"text": "He's asking me to read both files."}], offered, []), "")
        self.assertEqual(_planned_step([{"text": "Let me read both files first"}], offered, []), "read both files")

    def test_only_when_nothing_was_called_and_it_was_offered(self):
        self.assertEqual(self.plan("Let me read both files first", [{"name": "read_file"}]), "")
        self.assertEqual(_planned_step([{"text": "Let me read both files first"}], {"web_search"}, []), "")

    def test_a_tool_by_name_is_the_other_check(self):
        self.assertEqual(_planned_not_called([{"text": "Read the files, then call edit_file on the footer"}],
                                             "x", OFFERED, []), "edit_file")
        self.assertEqual(_planned_not_called([{"text": "Let me read both files first"}], "x", OFFERED, []), "")


class OutOfRoundsStandsInTheTurn(unittest.TestCase):
    def test_no_follow_through_after_running_out(self):
        """A turn that ran out of rounds said so; the limit isn't worked round
        by sending her back for more."""
        from unittest import mock

        from core import turnctx
        from llm import turns

        sent = []

        def rounds(payload, model, on_text, on_sentence):
            turns._last_raw["exchanges"] = [{"name": "read_file", "arguments": "{}", "result": "x"}]
            turns._last_raw["out_of_rounds"] = True
            return "I read both files but ran out of steps. Say no more; I'm going to fix it next."

        def follow(*a, **k):
            sent.append(a)
            return "done"

        spec = [{"type": "function", "function": {"name": n, "parameters": {}}} for n in ("read_file", "edit_file")]
        with turnctx.begin(source=None), \
                mock.patch("llm.turns._adaptive_on", return_value=False), \
                mock.patch("llm.turns._tool_rounds", side_effect=rounds), \
                mock.patch("llm.turns._follow_through", side_effect=follow), \
                mock.patch("llm.turns._log_tool_call"), \
                mock.patch("tools.specs", lambda *x, **k: spec), mock.patch("tools.begin_turn"), \
                mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
                mock.patch("llm.turns._calibrate", lambda answer, *x: answer), \
                mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)), \
                mock.patch("llm.turns._record_thoughts"), mock.patch("core.history.add_message"), \
                mock.patch("core.history.save"), mock.patch("core.history.maybe_summarize"), \
                mock.patch("core.transcript.add"), mock.patch("training.dataset.note_turn"), \
                mock.patch("mind.longterm.extract_in_background"):
            import llm

            llm.ask("fix the footer", "fake", remember=True)
        self.assertEqual(sent, [])


class PlanSendsHerBackForTheWholeJob(unittest.TestCase):
    def test_the_job_note_not_a_look_note(self):
        from unittest import mock

        from core import turnctx
        from llm import turns

        sent = []

        def rounds(payload, model, on_text, on_sentence):
            turns._last_raw["thinking"].append({"text": "Let me read both the HTML and CSS files first.", "called": []})
            turns._last_raw["exchanges"] = []
            return "Of course, Daddy~ 💕"

        def follow(payload, base, answer, model, on_text, on_sentence, prefix, nudge, **k):
            sent.append(nudge)
            return answer + " (fixed it)"

        spec = [{"type": "function", "function": {"name": n, "parameters": {}}} for n in ("read_file", "edit_file")]
        with turnctx.begin(source=None), \
                mock.patch("llm.turns._adaptive_on", return_value=False), \
                mock.patch("llm.turns._tool_rounds", side_effect=rounds), \
                mock.patch("llm.turns._follow_through", side_effect=follow), \
                mock.patch("llm.turns._log_tool_call"), \
                mock.patch("tools.specs", lambda *x, **k: spec), mock.patch("tools.begin_turn"), \
                mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
                mock.patch("llm.turns._calibrate", lambda answer, *x: answer), \
                mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)), \
                mock.patch("llm.turns._record_thoughts"), mock.patch("core.history.add_message"), \
                mock.patch("core.history.save"), mock.patch("core.history.maybe_summarize"), \
                mock.patch("core.transcript.add"), mock.patch("training.dataset.note_turn"), \
                mock.patch("mind.longterm.extract_in_background"):
            import llm

            llm.ask("fix the footer", "fake", remember=True)
        self.assertEqual(len(sent), 1)
        self.assertIn("your thinking decided to \u201cread both the HTML and CSS files\u201d", sent[0])
        self.assertIn("Do the whole job", sent[0])


if __name__ == "__main__":
    unittest.main()
