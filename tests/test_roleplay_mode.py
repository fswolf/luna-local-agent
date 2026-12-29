"""2026-12-02: in a scene she kept bringing up "your code, your servers, our
midnight debugging session". Forty lines about files and reminders, and the
full tool list, sat in front of every reply. Roleplay mode (tools.roleplay)
takes them away for your conversation; her toys stay, and reminders, jobs
and games keep their tools."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
from core import turnctx  # noqa: E402
from llm import prompts, session  # noqa: E402

ALL = ["read_file", "edit_file", "set_reminder", "web_search", "toy_vibrate"]


def spec(name):
    return {"type": "function", "function": {"name": name, "parameters": {}}}


def specs(only=None, **k):
    return [spec(n) for n in (ALL if only is None else [n for n in ALL if n in only])]


class Mode(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch("config.TOOLS_ROLEPLAY", True, create=True),
                  mock.patch.object(session, "_tools_supported", True)):
            p.start()
            self.addCleanup(p.stop)

    def test_your_conversation_is_roleplay_a_job_or_reminder_isnt(self):
        for source in ("typed", "voice", "station", "touch"):
            with turnctx.begin(source=source):
                self.assertTrue(session.roleplay(), source)
        for fields in ({"source": "reminder"}, {"source": "task"}, {"source": "job:backup", "job": "backup"},
                       {"source": "chat", "private": False}):
            with turnctx.begin(**fields):
                self.assertFalse(session.roleplay(), fields)
        with mock.patch("config.TOOLS_ROLEPLAY", False), turnctx.begin(source="typed"):
            self.assertFalse(session.roleplay())

    def test_no_tool_guide_and_no_clock_tools_in_her_prompt(self):
        # memory and her notes aren't the point (and would ask the embedding server)
        with turnctx.begin(source="typed"), mock.patch.object(prompts, "build_memory_prompt", return_value=""), \
                mock.patch.object(prompts, "build_self_prompt", return_value=""):
            self.assertEqual(prompts.build_tools_prompt(), "")
            system, _live = prompts.build_prompt_parts("hi")
            self.assertNotIn("get_datetime", system)
            self.assertNotIn("You have tools", system)
        with turnctx.begin(source="reminder"):
            self.assertIn("You have tools", prompts.build_tools_prompt())

    def test_only_her_toys_plugin_notes(self):
        import plugins

        with mock.patch.object(plugins, "prompt_lines", return_value="") as lines, turnctx.begin(source="typed"):
            prompts._plugin_lines(True)
        self.assertEqual(lines.call_args.kwargs["only"], plugins.ROLEPLAY)

    def test_the_toy_tools_are_what_it_keeps(self):
        import tools

        with mock.patch.dict(tools._EXTERNAL_GROUPS, {"toy_vibrate": "Toys"}), \
                mock.patch.dict(tools._REGISTRY, {"toy_vibrate": {"spec": spec("toy_vibrate"),
                                                                  "available": lambda: True}}):
            self.assertIn("toy_vibrate", tools.roleplay_names())
            self.assertNotIn("read_file", tools.roleplay_names())

    def test_it_can_still_change_its_clothes(self):
        import tools
        import tools.wardrobe  # noqa: F401  (registers it)

        with mock.patch.dict(tools._REGISTRY["change_outfit"], available=lambda: True), turnctx.begin(source="typed"):
            names = [s["function"]["name"] for s in tools.specs(only=tools.roleplay_names())]
        self.assertIn("change_outfit", names)
        self.assertFalse(set(names) & {"read_file", "run_command", "set_reminder", "more_tools"})


class Turn(unittest.TestCase):
    def ask(self, toys=(), source=None, text="*kisses your neck*", job=None):
        from llm import turns

        sent = {}

        def generate(payload, on_text=None, on_sentence=None):
            sent["plain"] = payload
            return "Mmm~"

        def rounds(payload, model, on_text=None, on_sentence=None):
            sent["tools"] = payload
            turns._last_raw["exchanges"] = []
            return "Mmm~ Say no more; I'm going to read the files you love so much."

        self.extract = mock.Mock()
        fields = {"source": source or "typed"}
        if job:
            fields.update(job=job)
        with mock.patch("config.TOOLS_ROLEPLAY", True, create=True), \
                mock.patch.object(session, "_tools_supported", True), \
                turnctx.begin(**fields), \
                mock.patch("llm.turns._adaptive_on", return_value=False), \
                mock.patch("llm.turns._tool_rounds", side_effect=rounds), \
                mock.patch("llm.turns._generate", side_effect=generate), \
                mock.patch("llm.turns._log_tool_call"), \
                mock.patch("tools.specs", side_effect=specs), mock.patch("tools.begin_turn"), \
                mock.patch("tools.roleplay_names", return_value=list(toys)), \
                mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
                mock.patch("llm.turns._calibrate", lambda answer, *x: answer), \
                mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)), \
                mock.patch("llm.turns._record_thoughts"), mock.patch("core.history.add_message"), \
                mock.patch("core.history.save"), mock.patch("core.history.maybe_summarize"), \
                mock.patch("core.transcript.add"), mock.patch("training.dataset.note_turn"), \
                mock.patch("mind.longterm.extract_in_background", self.extract), \
                mock.patch("life.reminders.extract_in_background") as rem:
            import llm

            llm.ask(text, "fake", remember=True, source=source)
        self.reminders = rem
        return sent

    def test_a_plain_reply_with_no_tools_and_no_worked_example(self):
        sent = self.ask()
        self.assertIn("plain", sent)
        self.assertNotIn("tools", sent["plain"])
        self.assertFalse(any(m.get("tool_calls") for m in sent["plain"]["messages"]))
        self.extract.assert_not_called()                   # a scene isn't facts
        self.reminders.assert_not_called()

    def test_her_toys_stay(self):
        sent = self.ask(toys=["toy_vibrate"])
        self.assertEqual([t["function"]["name"] for t in sent["tools"]["tools"]], ["toy_vibrate"])

    def test_a_promise_in_a_scene_isnt_sent_back(self):
        """With a toy running she has tools, but "I'm going to read you like a
        book" isn't a job: no follow-through, no note about edit_file."""
        with mock.patch("llm.turns._follow_through") as follow:
            self.ask(toys=["toy_vibrate"])
        follow.assert_not_called()

    def test_asked_to_remember_still_counts(self):
        self.ask(text="remember this: my favourite colour is purple")
        self.assertTrue(self.extract.called)
        self.assertTrue(self.extract.call_args.kwargs.get("asked"))
        self.assertIn("before", self.extract.call_args.kwargs)          # what "that" can point at

    def test_a_job_keeps_its_tools(self):
        sent = self.ask(source="job:backup", job="backup", text="run the backup")
        self.assertEqual(len(sent["tools"]["tools"]), len(ALL))


class Switch(unittest.TestCase):
    def test_roleplay_command(self):
        from commands import settings as cmd
        from web import settings_web

        with mock.patch.object(settings_web, "change", return_value=(True, "saved", {})) as change, \
                mock.patch("config.TOOLS_ROLEPLAY", False, create=True), mock.patch("ui.add_message") as said:
            self.assertTrue(cmd.handle("/roleplay"))
            change.assert_called_with("tools.roleplay", True)
            self.assertIn("Roleplay mode on", said.call_args[0][1])
            cmd.handle("/roleplay off")
            change.assert_called_with("tools.roleplay", False)
            change.reset_mock()
            cmd.handle("/roleplay maybe")
            change.assert_not_called()

    def test_in_the_settings_pane_under_voice(self):
        """Its own section, straight after Voice; not in the Tab pane's pages."""
        from ui import launcher, settings_pane

        self.assertEqual(settings_pane._section("tools.roleplay"), ("roleplay", "Roleplay"))
        self.assertEqual(settings_pane._short("tools.roleplay", "roleplay"), "roleplay")
        with mock.patch.object(settings_pane.view, "set_filter", ""), mock.patch.object(settings_pane.view, "set_all", False):
            keys = [key for key, _title, _paths in settings_pane._groups()]
        self.assertEqual(keys[keys.index("voice") + 1], "roleplay")
        self.assertFalse([e for e in launcher.entries() if e[2] == "/roleplay"])
        self.assertIn("No tool calls, except changing clothes, its nightstand and adult toys", settings_pane.describe("tools.roleplay")[1])

    def test_a_setting_that_applies_now(self):
        from config import schema

        self.assertEqual(config.SETTINGS["tools.roleplay"], ("TOOLS_ROLEPLAY", True))
        self.assertIn("tools.roleplay", schema.BASIC)


if __name__ == "__main__":
    unittest.main()
