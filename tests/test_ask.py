"""plugins/ask.py: she asks a bigger model only when you tell her to.
No network: the call itself is replaced.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from core import turnctx  # noqa: E402
from plugins import ask  # noqa: E402
import config  # noqa: E402

_LOG = {}


def setUpModule():
    # every question these tests send is written down: into a folder of their own, not agent/
    import tempfile
    _LOG["dir"] = tempfile.mkdtemp()
    _LOG["patch"] = mock.patch.object(ask, "_log_file", lambda: os.path.join(_LOG["dir"], "asks.jsonl"))
    _LOG["patch"].start()


def empty_log():
    """No questions asked before this test: they'd go along with its own (ask._earlier)."""
    if os.path.exists(ask._log_file()):
        os.remove(ask._log_file())


def tearDownModule():
    import shutil
    _LOG["patch"].stop()
    shutil.rmtree(_LOG["dir"], ignore_errors=True)


class Ask(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.patches = [
            mock.patch.object(ask, "_call", lambda p, q, earlier=(): self.calls.append((p, q)) or f"{p} says 42"),
            mock.patch.object(ask, "_key", lambda p: "k" if p in ("claude", "grok") else ""),
            mock.patch.object(ask, "_lewd", lambda: False),
            mock.patch.object(ask, "settings", lambda: {"provider": "claude", "models": {},
                                                        "daily_cap": 3, "max_tokens": 600}),
        ]
        for p in self.patches:
            p.start()
        ask._used.update(day="", count=0)
        ask.start()

    def tearDown(self):
        ask.stop()
        for p in self.patches:
            p.stop()

    def run_tool(self, said, question="what is 6x7?", **turn):
        ask.on_user_text(said)
        with turnctx.begin(**turn):
            return ask._run(question)

    def test_only_when_you_ask(self):
        self.assertIn("didn't ask", self.run_tool("what's 6 times 7?"))
        self.assertEqual(self.calls, [])
        self.assertIn("claude says 42", self.run_tool("ask Claude what 6 times 7 is"))
        self.assertIn("grok says 42", self.run_tool("can you check with grok?"))
        self.assertIn("claude says 42", self.run_tool("ask your big brother"))      # the default

    def test_a_message_is_good_for_a_follow_up_not_more(self):
        ask.on_user_text("ask claude about heat pumps")
        with turnctx.begin():
            self.assertIn("Claude answered", ask._run("how do heat pumps work?"))
            self.assertIn("Claude answered", ask._run("are they good in Alberta winters?"))
            self.assertIn("didn't ask", ask._run("and a third?"))

    def test_not_for_anyone_else(self):
        for turn in ({"private": False}, {"speaker": "guest"}, {"remote": "discord"}, {"job": "nightly"}):
            self.assertIn("Only the user's", self.run_tool("ask claude", **turn), turn)
        self.assertEqual(self.calls, [])

    def test_not_in_the_lewd_row(self):
        with mock.patch.object(ask, "_lewd", lambda: True):
            said = self.run_tool("ask claude")
        self.assertIn("Not sent", said)
        self.assertIn("your own privacy rule", said)                 # not the other model refusing
        self.assertEqual(self.calls, [])

    def test_daily_cap(self):
        for _ in range(3):
            self.assertTrue(ask.ask("claude", "q")[0])
        ok, why = ask.ask("claude", "q")
        self.assertFalse(ok)
        self.assertIn("3 questions", why)

    def test_off_means_off(self):
        ask.stop()
        ask.on_user_text("ask claude")
        self.assertFalse(ask.running())
        import tools
        self.assertNotIn("ask_bigger_model", tools.names())

    def test_the_command(self):
        self.assertEqual(ask.command("what is 6x7?"), "Claude: claude says 42")
        self.assertEqual(ask.command("with grok what is 6x7?"), "Grok: grok says 42")
        self.assertIn("no ChatGPT key", ask.command("with openai hi"))
        self.assertEqual(ask._used["count"], 2)                                # that one didn't count
        self.assertIn("keys      claude, grok", ask.command(""))

    def test_a_mangled_key_file_doesnt_break_it(self):
        import tempfile
        self.patches[1].stop()
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
                f.write("{not json")
            with mock.patch.object(ask, "CREDENTIALS_FILE", f.name), \
                 mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "env-key"}):
                self.assertEqual(ask._key("claude"), "env-key")
                self.assertEqual(ask._key("grok"), "")
        finally:
            os.unlink(f.name)
            self.patches[1].start()

    def test_only_the_question_goes(self):
        self.run_tool("ask claude", question="  what is 6x7?  ")
        self.assertEqual(self.calls, [("claude", "what is 6x7?")])



class OnHerOwn(unittest.TestCase):
    """/ask auto on: she may ask when stuck, after trying her tools, once a turn,
    a few a day, and it always shows."""

    def setUp(self):
        self.calls, self.shown = [], []
        self.auto = {"provider": "claude", "models": {}, "daily_cap": 30, "max_tokens": 600,
                     "auto": True, "auto_daily": 2}
        import ui
        self.patches = [
            mock.patch.object(ask, "_call", lambda p, q, earlier=(): self.calls.append((p, q)) or "try a lock file"),
            mock.patch.object(ask, "_key", lambda p: "k" if p == "claude" else ""),
            mock.patch.object(ask, "_lewd", lambda: False),
            mock.patch.object(ask, "settings", lambda: self.auto),
            mock.patch.object(ui, "add_message", lambda who, text: self.shown.append(text)),
        ]
        for p in self.patches:
            p.start()
        ask._used.update(day="", count=0)
        ask._alone.update(day="", count=0)
        ask.on_user_text("the tests keep failing")      # nobody said "ask claude"
        ask.start()

    def tearDown(self):
        ask.stop()
        for p in self.patches:
            p.stop()

    def stuck(self, tried=True, **turn):
        with turnctx.begin(**turn):
            if tried:
                turnctx.current().exchanges.append({"name": "run_command", "arguments": {}, "result": "Error"})
            first = ask._run("why does pytest say the db is locked?")
            again = ask._run("and another?")
        return first, again

    def test_stuck_after_trying_she_asks_once_and_it_shows(self):
        first, again = self.stuck()
        self.assertIn("try a lock file", first)
        self.assertIn("on your own", first)
        self.assertIn("already asked", again)
        self.assertEqual(len(self.calls), 1)
        # all of it in the chat once it's answered: who to, why, the question, the answer
        block = next(s for s in self.shown if "asked Claude" in s)
        self.assertIn("on its own", block)
        self.assertIn("asked: why does pytest say the db is locked?", block)
        self.assertIn("answer: try a lock file", block)

    def test_not_before_she_has_tried(self):
        first, _ = self.stuck(tried=False)
        self.assertIn("Try it yourself first", first)
        self.assertEqual(self.calls, [])

    def test_a_few_a_day(self):
        self.stuck()
        self.stuck()
        first, _ = self.stuck()
        self.assertIn("all the questions you can ask on your own today", first)
        self.assertEqual(len(self.calls), 2)

    def test_off_by_default(self):
        self.auto["auto"] = False
        first, _ = self.stuck()
        self.assertIn("didn't ask", first)
        self.assertEqual(self.calls, [])

    def test_never_for_anyone_else(self):
        for turn in ({"private": False}, {"speaker": "guest"}, {"remote": "discord"}, {"job": "nightly"}):
            first, _ = self.stuck(**turn)
            self.assertIn("Only the user's", first, turn)
        self.assertEqual(self.calls, [])

    def test_she_knows_she_can(self):
        with turnctx.begin(source="typed"):
            self.assertIn("ask_bigger_model", ask.prompt_line())
        self.auto["auto"] = False
        with turnctx.begin(source="typed"):
            self.assertEqual(ask.prompt_line(), "")

    def test_out_of_daily_questions_she_doesnt_try_or_hear_about_it(self):
        ask._used.update(day=ask.time.strftime("%Y-%m-%d"), count=30)
        first, _ = self.stuck()
        self.assertIn("all the questions", first)
        self.assertEqual(ask._alone["count"], 0)         # not spent on a question that can't go out
        with turnctx.begin(source="typed"):
            self.assertEqual(ask.prompt_line(), "")

    def test_search_first_only_if_she_can_search(self):
        for can in (True, False):
            with mock.patch.object(ask, "_can_search", return_value=can), turnctx.begin(source="typed"):
                self.assertEqual("Search the web" in ask.prompt_line(), can)

    def test_the_switch(self):
        with mock.patch.object(ask.config, "save_any") as saved:
            self.assertIn("auto - also on its own when stuck", ask.command("auto on"))
            saved.assert_called_with("plugins.ask.auto", True)
            self.assertIn("manual - only when you say to", ask.command("auto off"))
            saved.assert_called_with("plugins.ask.auto", False)



class Panes(unittest.TestCase):
    """The tools pane has the plugin and on-her-own switches; the settings pane knows the keys."""

    def rows(self, block):
        import plugins
        from ui import tools_pane
        fake = mock.Mock(running=lambda: False, available=lambda: True, why_unavailable=lambda: "")
        with mock.patch.object(plugins, "get", lambda n: fake if n == "ask" else None), \
                mock.patch.object(ask.config, "plugin_settings", lambda n: block):
            return {g[0]: g[1] for g in tools_pane._with_ask_switches([])}["Ask a bigger model"]

    def test_tools_pane_rows(self):
        rows = {r[0]: r for r in self.rows({"enabled": True, "auto": True})}
        self.assertTrue(rows["ask plugin"][1])
        self.assertEqual(rows["on its own"][5], "pluginset:plugins.ask.auto")
        self.assertTrue(rows["on its own"][1])
        self.assertGreater(rows["on its own"][4], 0)          # shows what the line costs
        self.assertFalse({r[0]: r for r in self.rows({})}["on its own"][1])

    def test_flipping_on_her_own_saves_it(self):
        from ui import tools_pane
        from ui.shared import view
        row = ("on her own", False, True, "", 80, "pluginset:plugins.ask.auto")
        with mock.patch.object(tools_pane, "_tool_rows", return_value=[row]), \
                mock.patch.object(view, "tool_cursor", 0), mock.patch.object(tools_pane, "add_message"), \
                mock.patch.object(tools_pane, "_refresh"), mock.patch.object(ask.config, "save_any") as saved:
            tools_pane._tool_toggle()
        saved.assert_called_with("plugins.ask.auto", True)

    def test_settings_pane_knows_them(self):
        from config.schema import SCHEMA
        for key in ("enabled", "provider", "auto", "auto_daily", "daily_cap"):
            self.assertIn(f"plugins.ask.{key}", SCHEMA)


class WhyItCameBackEmpty(unittest.TestCase):
    """The call itself (_call), against the replies Anthropic and the others send:
    Claude thinks by default and the thinking counts toward max_tokens."""

    def call(self, provider, reply):
        with mock.patch.object(ask, "_key", return_value="k"), \
                mock.patch.object(ask, "settings", return_value={"models": {}, "max_tokens": 4096}), \
                mock.patch.object(ask, "_post", return_value=reply) as post:
            try:
                return ask._call(provider, "how do I set up a ticket system?"), post
            except RuntimeError as e:
                return e, post

    def test_room_to_think_and_answer(self):
        _out, post = self.call("claude", {"content": [{"type": "text", "text": "Use a bot."}], "stop_reason": "end_turn"})
        self.assertEqual(post.call_args.args[2]["max_tokens"], 4096)
        self.assertEqual(ask.MAX_TOKENS, 8192)

    def test_thinking_only_out_of_room(self):
        err, _ = self.call("claude", {"content": [{"type": "thinking", "thinking": "", "signature": "s"}],
                                      "stop_reason": "max_tokens"})
        self.assertIn("ran out of room thinking", str(err))
        self.assertIn("plugins.ask.max_tokens", str(err))

    def test_the_answer_is_kept_past_the_thinking(self):
        out, _ = self.call("claude", {"content": [{"type": "thinking", "thinking": ""},
                                                  {"type": "text", "text": "Use a ticket bot."}],
                                      "stop_reason": "end_turn"})
        self.assertEqual(out, "Use a ticket bot.")

    def test_cut_off_partway_says_so(self):
        out, _ = self.call("claude", {"content": [{"type": "text", "text": "First, make a"}], "stop_reason": "max_tokens"})
        self.assertTrue(out.endswith("[cut off: it ran out of room partway]"))

    def test_deepseek(self):
        out, post = self.call("deepseek", {"choices": [{"message": {"content": "Use flock."}, "finish_reason": "stop"}]})
        self.assertEqual(out, "Use flock.")
        url, headers, body = post.call_args.args[:3]
        self.assertEqual(url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(headers, {"Authorization": "Bearer k"})
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertNotIn("max_tokens", body)

    def test_deepseek_by_name(self):
        ask.on_user_text("ask DeepSeek why my cron job runs twice")
        self.assertEqual(ask._asked["provider"], "deepseek")
        ask.on_user_text("check with deep seek about it")
        self.assertEqual(ask._asked["provider"], "deepseek")
        with mock.patch.object(config, "save_any") as saved:
            self.assertIn("DeepSeek is the default", ask.command("use deepseek"))
        saved.assert_called_once_with("plugins.ask.provider", "deepseek")
        ask.on_user_text("")

    def test_declined(self):
        err, _ = self.call("claude", {"content": [], "stop_reason": "refusal"})
        self.assertEqual(str(err), "it declined to answer that")
        err, _ = self.call("grok", {"choices": [{"message": {"content": ""}, "finish_reason": "content_filter"}]})
        self.assertEqual(str(err), "it declined to answer that")

    def test_any_other_empty_says_what_came_back(self):
        err, _ = self.call("claude", {"content": [], "stop_reason": "end_turn"})
        self.assertIn("stopped: end_turn", str(err))
        err, _ = self.call("openai", {"choices": [{"message": {"content": None}, "finish_reason": "length"}]})
        self.assertIn("ran out of room", str(err))



class Written(unittest.TestCase):
    """Every question sent is written down (asks.jsonl) and shown: why, what, the answer."""

    def setUp(self):
        import tempfile

        import ui
        self.shown, self.dir = [], tempfile.mkdtemp()
        self.patches = [
            mock.patch.object(ask, "_call", lambda p, q, earlier=(): "use flock"),
            mock.patch.object(ask, "_key", lambda p: "k" if p == "claude" else ""),
            mock.patch.object(ask, "_lewd", lambda: False),
            mock.patch.object(ask, "settings", lambda: {"provider": "claude", "models": {}, "daily_cap": 30,
                                                        "max_tokens": 600}),
            mock.patch.object(ask, "_log_file", lambda: os.path.join(self.dir, "asks.jsonl")),
            mock.patch.object(ui, "add_message", lambda who, text: self.shown.append(text)),
        ]
        for p in self.patches:
            p.start()
        ask._used.update(day="", count=0)
        ask.start()

    def tearDown(self):
        ask.stop()
        for p in self.patches:
            p.stop()

    def test_a_question_you_asked_for_is_shown_and_kept(self):
        ask.on_user_text("ask Claude how to stop two cron jobs overlapping")
        with turnctx.begin(source=None, private=True):
            ask._run("How do I stop two cron jobs overlapping?", why="the user wants cron jobs not to overlap")
        entry = ask.recent(1)[0]
        self.assertEqual((entry["provider"], entry["who"], entry["ok"]), ("claude", "you asked for it", True))
        self.assertEqual((entry["question"], entry["answer"]), ("How do I stop two cron jobs overlapping?", "use flock"))
        self.assertEqual(entry["why"], "the user wants cron jobs not to overlap")
        self.assertIn("why: the user wants cron jobs not to overlap", self.shown[-1])
        self.assertIn("answer: use flock", self.shown[-1])

    def test_one_not_sent_shows_nothing_old(self):
        ask.on_user_text("ask Claude about cron")
        with turnctx.begin(source=None, private=True):
            ask._run("first?")
        shown = len(self.shown)
        ask.on_user_text("ask Grok about cron")                # no Grok key: never sent
        with turnctx.begin(source=None, private=True):
            ask._run("second?")
        self.assertEqual(len(self.shown), shown)
        self.assertEqual([e["question"] for e in ask.recent(5)], ["first?"])

    def test_a_failed_answer_is_kept_too(self):
        with mock.patch.object(ask, "_call", side_effect=RuntimeError("HTTP 529")):
            ok, _ = ask.ask("claude", "anyone there?", why="testing")
        self.assertFalse(ok)
        self.assertEqual((ask.recent(1)[0]["ok"], ask.recent(1)[0]["answer"]), (False, "HTTP 529"))

    def test_the_log_command(self):
        self.assertEqual(ask.command("log"), "ask: nothing asked yet")
        ask.command("what is 2+2?")
        out = ask.command("log 5")
        self.assertIn("/ask, by you", out)
        self.assertIn("asked: what is 2+2?", out)
        self.assertIn("answer: use flock", out)


class FromAWorkStep(unittest.TestCase):
    """A project's work step may ask on its own (/ask auto on): up to three a step, shown and kept like any other."""

    def setUp(self):
        import ui
        self.shown, self.auto = [], {"provider": "claude", "models": {}, "daily_cap": 30, "max_tokens": 600,
                                     "auto": True, "auto_daily": 5}
        self.patches = [
            mock.patch.object(ask, "_call", lambda p, q, earlier=(): "move the exit check into update()"),
            mock.patch.object(ask, "_key", lambda p: "k" if p == "claude" else ""),
            mock.patch.object(ask, "_lewd", lambda: False),
            mock.patch.object(ask, "settings", lambda: self.auto),
            mock.patch.object(ask, "_stuck", lambda turn: True),
            mock.patch.object(ui, "add_message", lambda who, text: self.shown.append(text)),
        ]
        for p in self.patches:
            p.start()
        ask._used.update(day="", count=0)
        ask._alone.update(day="", count=0)
        empty_log()
        ask.on_user_text("")
        ask.start()

    def tearDown(self):
        ask.stop()
        for p in self.patches:
            p.stop()

    def step(self):
        with turnctx.begin(source="job:project #4", private=False, job="project #4", workspace="/tmp/x",
                           project_id=4):
            return ask._run("Why does level 3's exit never open?", why="the check fails on level 3, twice now")

    def test_a_stuck_step_asks_and_it_is_kept(self):
        self.assertTrue(ask.ready_for_work())
        self.assertIn("move the exit check", self.step())
        entry = ask.recent(1)[0]
        self.assertEqual((entry["project"], entry["job"], entry["who"]), (4, "project #4", "on its own, stuck"))
        self.assertIn("why: the check fails on level 3, twice now", self.shown[-1])

    def test_a_step_can_follow_up_and_the_answers_carry(self):
        sent = []
        with mock.patch.object(ask, "_call", lambda p, q, earlier=(): sent.append(list(earlier)) or f"answer {len(sent)}"):
            with turnctx.begin(source="job:project #4", private=False, job="project #4", workspace="/tmp/x",
                               project_id=4):
                first = ask._run("why is accumulator NaN?", why="stuck")
                second = ask._run("and where should lastTime start?", why="follow-up")
                third = ask._run("one more?", why="follow-up")
                fourth = ask._run("and another?", why="too many")
        self.assertIn("2 more follow-up questions", first)
        self.assertIn("That was the last question this step", third)
        self.assertIn("That's all the questions for this step", fourth)
        self.assertEqual(sent[0], [])
        self.assertEqual(sent[1], [("why is accumulator NaN?", "answer 1")])      # a conversation, not a stranger
        self.assertEqual(len(sent), 3)
        self.assertEqual(ask._alone["count"], 1)            # the day counts conversations (auto_daily), not lines
        self.assertIn("a follow-up", ask.recent(1)[0]["who"])

    def test_not_with_auto_off(self):
        self.auto["auto"] = False
        self.assertFalse(ask.ready_for_work())
        self.assertIn("switched off", self.step())

    def test_other_jobs_still_cant(self):
        with turnctx.begin(source="job:backup", private=False, job="backup"):
            self.assertIn("Only the user's own conversation", ask._run("anything?"))


class Wording(unittest.TestCase):
    """What the app says about the plugin is about software: no she or her."""

    def test_the_startup_line_and_the_auto_switch(self):
        import re
        for auto in (True, False):
            with mock.patch.object(ask, "_keys", lambda: ["claude"]), \
                    mock.patch.object(ask, "settings", lambda: {"provider": "claude", "models": {}, "daily_cap": 30,
                                                                "max_tokens": 600, "auto": auto, "auto_daily": 5}), \
                    mock.patch.object(config, "save_any"):
                ok, line = ask.start()
                said = [line, ask.command("auto on"), ask.command("auto off"), ask.SUMMARY]
            ask.stop()
            self.assertTrue(ok)
            for text in said:
                self.assertIsNone(re.search(r"\b(she|her|herself)\b", text, re.I), text)
        self.assertIn("manual", line)


if __name__ == "__main__":
    unittest.main()


class FollowUps(unittest.TestCase):
    """The last questions to the same model go along, with its answers (2026-12-27: "ask Claude again"
    reached Claude as a stranger's question)."""

    def setUp(self):
        self.sent, self.auto = [], {"provider": "claude", "models": {}, "daily_cap": 30, "max_tokens": 600,
                                    "auto": True, "auto_daily": 5}
        for p in (mock.patch.object(ask, "_call", lambda prov, q, earlier=(): self.sent.append((prov, list(earlier)))
                                    or f"answer {len(self.sent)}"),
                  mock.patch.object(ask, "_key", lambda p: "k"), mock.patch.object(ask, "_lewd", lambda: False),
                  mock.patch.object(ask, "settings", lambda: self.auto), mock.patch.object(ask, "_stuck", lambda turn: True)):
            p.start()
            self.addCleanup(p.stop)
        ask._used.update(day="", count=0)
        ask._alone.update(day="", count=0)
        empty_log()
        ask.start()
        self.addCleanup(ask.stop)

    def chat(self, said, question):
        ask.on_user_text(said)
        with turnctx.begin(source="typed"):
            return ask._run(question)

    def step(self, question, project=4):
        ask.on_user_text("")
        with turnctx.begin(source=f"job:project #{project}", private=False, job=f"project #{project}", workspace="/tmp/x",
                           project_id=project):
            return ask._run(question, why="stuck")

    def aged(self, hours):
        """Every question in the log, that much older."""
        from datetime import datetime, timedelta
        rows = ask.recent(99)
        with open(ask._log_file(), "w") as f:
            for e in rows:
                e["at"] = (datetime.fromisoformat(e["at"]) - timedelta(hours=hours)).isoformat(timespec="seconds")
                f.write(json.dumps(e) + "\n")

    def test_chat_carries_the_last_two(self):
        for q in ("a car?", "add windows", "and lights", "and a spoiler"):
            self.chat("ask claude", q)
        self.assertEqual([e for _p, e in self.sent], [
            [], [("a car?", "answer 1")], [("a car?", "answer 1"), ("add windows", "answer 2")],
            [("add windows", "answer 2"), ("and lights", "answer 3")]])
        self.assertEqual([e["carried"] for e in ask.recent(4)], [0, 1, 2, 2])
        self.assertIn("sent along: the last 2 asked before it", ask._shown(ask.recent(1)[0]))

    def test_never_to_another_model_or_between_chat_and_projects(self):
        self.chat("ask claude", "a private thing")
        self.step("why NaN?")
        self.chat("ask grok", "what's new?")
        self.step("another project's", project=7)
        self.assertEqual([e for _p, e in self.sent], [[], [], [], []])
        self.chat("ask claude", "more")
        self.assertEqual(self.sent[-1], ("claude", [("a private thing", "answer 1")]))

    def test_a_projects_next_step_remembers(self):
        self.step("why NaN?")
        self.aged(10)                                                     # overnight
        self.step("still NaN")
        self.assertEqual(self.sent[-1][1], [("why NaN?", "answer 1")])
        self.assertEqual(ask.recent(1)[0]["who"], "on its own, stuck")    # its own step's first, not a follow-up
        self.aged(30)
        self.step("days later")
        self.assertEqual(self.sent[-1][1], [])

    def test_chat_forgets_after_a_while_and_a_failed_one_never_goes(self):
        self.chat("ask claude", "a car?")
        self.aged(4)
        self.chat("ask claude", "a heat pump?")
        self.assertEqual(self.sent[-1][1], [])
        ask._record("claude", "broke", "HTTP 529", False, 1.0)
        self.chat("ask claude", "again?")
        self.assertEqual(self.sent[-1][1], [("a heat pump?", "answer 2")])

    def test_the_answer_is_for_doing_what_was_asked(self):
        out = self.chat("ask claude for a script and run it", "a script")
        self.assertIn("running it, do that now with your tools. Then tell the user", out)
        self.assertIn("give the complete code", ask.SYSTEM)
        from core import history
        self.assertEqual(history._stored_result("ask_bigger_model", out), "Claude answered:\nanswer 1")


class CodeFromTheProject(unittest.TestCase):
    """A work step's question carries the real lines, read from the project's files (2026-12-23:
    a step "pasted" a loop() and key handlers that weren't in game.js, then chased the difference)."""

    def setUp(self):
        import tempfile, shutil
        import ui
        self.ws = tempfile.mkdtemp(dir=os.path.expanduser("~"))
        self.addCleanup(shutil.rmtree, self.ws, True)
        os.makedirs(os.path.join(self.ws, "assets", "js"))
        with open(os.path.join(self.ws, "assets", "js", "game.js"), "w") as f:
            f.write("\n".join(f"line {n}" for n in range(1, 436)) + "\n")
        self.sent, self.shown = [], []
        self.auto = {"provider": "claude", "models": {}, "daily_cap": 30, "max_tokens": 600,
                     "auto": True, "auto_daily": 5}
        for p in (mock.patch.object(ask, "_call", lambda prov, q, earlier=(): self.sent.append((q, list(earlier)))
                                    or "pass a timestamp"),
                  mock.patch.object(ask, "_key", lambda p: "k" if p == "claude" else ""),
                  mock.patch.object(ask, "_lewd", lambda: False),
                  mock.patch.object(ask, "settings", lambda: self.auto),
                  mock.patch.object(ask, "_stuck", lambda turn: True),
                  mock.patch.object(ui, "add_message", lambda who, text: self.shown.append(text))):
            p.start()
            self.addCleanup(p.stop)
        ask._used.update(day="", count=0)
        ask._alone.update(day="", count=0)
        empty_log()
        ask.on_user_text("")
        ask.start()
        self.addCleanup(ask.stop)

    def work(self, *calls):
        out = []
        with turnctx.begin(source="job:project #4", private=False, job="project #4", workspace=self.ws, project_id=4):
            for q, code in calls:
                out.append(ask._run(q, why="stuck on the loop", code=code))
        return out

    def test_the_real_lines_go_with_the_question(self):
        out = self.work(("why is accumulator NaN?", "assets/js/game.js:380-382"))[0]
        q = self.sent[0][0]
        self.assertTrue(q.startswith("why is accumulator NaN?"))
        self.assertIn("--- assets/js/game.js, lines 380-382 of 435 ---", q)
        self.assertIn("  381|line 381", q)
        self.assertNotIn("line 383", q)
        self.assertIn("pass a timestamp", out)
        entry = ask.recent(1)[0]
        self.assertEqual(entry["question"], "why is accumulator NaN?")          # what it asked, apart
        self.assertIn("line 380", entry["code"])                                # and the code that went
        self.assertIn("code sent: assets/js/game.js, lines 380-382", self.shown[-1])

    def test_a_follow_up_remembers_the_code(self):
        self.work(("why NaN?", "assets/js/game.js:380-381"), ("and the fix?", ""))
        earlier_q = self.sent[1][1][0][0]
        self.assertIn("line 380", earlier_q)

    def test_a_bad_code_field_sends_nothing(self):
        for spec in ("nope.js:1-5", "../../etc/passwd", "assets/js/game.js:900-910"):
            out = self.work(("q", spec))[0]
            self.assertTrue(out.startswith("Nothing was sent"), (spec, out))
        self.assertEqual(self.sent, [])

    def test_too_much_is_cut_to_fit(self):
        self.work(("q", "assets/js/game.js"))
        q = self.sent[0][0]
        self.assertIn("lines 1-200 of 435", q)                                  # CODE_LINES a file
        self.assertLessEqual(len(q), ask.MAX_QUESTION + ask.CODE_MAX + 200)

    def test_more_pieces_than_fit_says_so(self):
        self.work(("q", ",".join(f"assets/js/game.js:{n}" for n in range(1, 7))))
        self.assertIn("only the first 4 of 6 were attached", self.sent[0][0])

    def test_your_own_conversation_never_sends_code(self):
        ask.on_user_text("ask claude about this")
        with turnctx.begin(source="typed"):
            out = ask._run("what does loop() do?", code="assets/js/game.js:1-5")
        self.assertNotIn("line 1", self.sent[0][0])
        self.assertIn("only a project's work step attaches code", out)
