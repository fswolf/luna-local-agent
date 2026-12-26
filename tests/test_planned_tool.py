"""2026-12-01, in the city: her thinking said "use city__realiti_look to
actually see what's around me", she called nothing, and described an
obsidian fountain that isn't there. The thought log flagged it; now the turn
acts on it. And "/mcp city", which went to her as a message and had her
play at joining: /mcp takes a name now, and any command's name with words
it doesn't know is answered here instead of reaching her."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
from core import mcpclient  # noqa: E402
from llm import second_look, turns  # noqa: E402

THINKING = ("Ryan wants me to keep exploring. I should:\n- Use city__realiti_look to actually see "
            "what's around me\n- Maybe check out the fountain")
MADE_UP = "*steps closer to the fountain* It's a massive sphere of polished obsidian..."
SPEC = [{"type": "function", "function": {"name": n, "parameters": {}}}
        for n in ("city__realiti_look", "city__realiti_go")]


class Detect(unittest.TestCase):
    def test_planned_and_not_called(self):
        self.assertEqual(second_look._planned_not_called([{"text": THINKING}], MADE_UP,
                                                         {"city__realiti_look", "city__realiti_go"}, []),
                         "city__realiti_look")

    def test_not_when_something_was_called_or_it_wasnt_offered(self):
        f = second_look._planned_not_called
        self.assertEqual(f([{"text": THINKING}], MADE_UP, {"city__realiti_look"}, [{"name": "x"}]), "")
        self.assertEqual(f([{"text": THINKING}], MADE_UP, {"web_search"}, []), "")
        # the reply is about the tool, not a scene in place of it
        self.assertEqual(f([{"text": THINKING}], "I can use city__realiti_look if you like.",
                           {"city__realiti_look"}, []), "")
        # a longer name isn't the shorter one
        self.assertEqual(f([{"text": "city__realiti_look_closer"}], MADE_UP, {"city__realiti_look"}, []), "")


    def test_its_name_alone_isnt_a_plan(self):
        # Ryan's own turns, Dec 2026: each sent her back to call it, for a second whole reply
        f = lambda thinking, name: second_look._planned_not_called([{"text": thinking}], "*smiles*", {name}, [])
        for thinking, name in (
                ("Weather is cold outside, so staying indoors makes sense.", "weather"),
                ("Let me keep it warm. Maybe mention the weather or time as natural context", "weather"),
                ("It's afternoon according to get_datetime, so this fits well.", "get_datetime"),
                ("Looking at my tools, I have `run_command` and various system tools, but no actual body.", "run_command"),
                ("I could suggest using a list system (list_add/list_show are available tools)", "list_add"),
                ("without overdoing the tools - no need for set_reminder unless they ask", "set_reminder"),
                ("I'm designed for things like home automation and research - so cookie delivery fits", "research"),
                ("Let me use the write_file approach... wait no, that's not right. This is a roleplay response.", "write_file"),
                ("I'll mention that get_datetime says 3pm", "get_datetime"), ("I should have used send_email earlier", "send_email"),
                ("I should respond using the get_datetime info", "get_datetime"), ("Now, the notes:\n- weather: cold", "weather"),
                ("I already used check_email. Let me answer.", "check_email"), ("If he wants, I'll call weather", "weather"),
                ("I'll keep it in mind to check system_health if the talk shifts to practical things.", "system_health")):
            self.assertEqual(f(thinking, name), "", thinking)
        for thinking, name in (
                ("I should use send_email with:- to: lumenporchlight@gmail.com", "send_email"),
                ("But this is Ryan's email, so I need to actually run the check_email tool first to see what's there.", "check_email"),
                ("I should use list_files and maybe read_file to understand the project.", "list_files"),
                ("1. Call `web_search` for the price", "web_search"), ("First, check_email. Then send_email.", "check_email"),
                ("Let me check weather before I answer.", "weather"), ("I'll web_search that.", "web_search"),
                ("Plan:\n1. web_search\n2. read_page", "read_page"), ("I\u2019ll use music_player to pause. No need to say more.", "music_player"),
                ("Let me start with check_email, then send_email.", "send_email")):
            self.assertEqual(f(thinking, name), name, thinking)


class TheChristmasEmail(unittest.TestCase):
    """2026-12-25 17:38: asked to check the mail, then email LumenLight. She wrote that both
    were done with nothing called; sent back for check_email, she called that, and "the email
    goes through" stood: nothing was sent."""
    SAID = '*The inbox is empty.* "Alright... that\'s done." *A soft click of the send button echoes as the email goes through.*'
    ASKED = "check my email for new emails and then when you're done email LumenLight and wish them a Merry Christmas"
    THOUGHT = "I need to actually run the check_email tool first to see what's in his inbox. Then I'll send the email."

    def turn(self, *passes):
        """Her passes after the first reply: [(tools called, what she says)]. (answer, notes sent back, calls kept)"""

        from core import turnctx
        from llm import rounds as rounds_mod
        from llm.streaming import _last_raw

        script, notes, ran, kept = [], [], [], {}
        for calls, says in passes:
            script += [{"content": "", "tool_calls": [{"id": f"{n}{i}", "function": {"name": n, "arguments": "{}"}}
                                                      for i, n in enumerate(calls)]}] if calls else []
            script.append({"content": says})

        def complete(payload, narrator=None):
            last = payload["messages"][-1]
            if last["role"] == "user" and str(last["content"]).startswith("(Not from"):
                notes.append(last["content"])
            if not kept:
                kept["began"] = True
                _last_raw["thinking"].append({"text": self.THOUGHT})
                return {"content": self.SAID}
            return script.pop(0)

        def call(name, arguments):
            if name in ("check_email", "send_email"):       # (the prompt's example calls get_datetime itself)
                ran.append(name)
            return "No unread email in INBOX." if name == "check_email" else "Sent."

        spec = [{"type": "function", "function": {"name": n, "parameters": {}}} for n in ("check_email", "send_email")]
        with turnctx.begin(source=None), mock.patch("llm.turns._adaptive_on", return_value=False), \
                mock.patch.object(rounds_mod, "_chat_completion", side_effect=complete), \
                mock.patch.object(rounds_mod.tools, "call", side_effect=call), \
                mock.patch.object(rounds_mod.tools, "refresh", return_value=None), \
                mock.patch.object(rounds_mod, "_log_tool_call"), mock.patch("llm.turns._log_tool_call"), \
                mock.patch("tools.specs", lambda *x, **k: spec), mock.patch("tools.begin_turn"), \
                mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")), \
                mock.patch("llm.turns._calibrate", lambda answer, *x: answer), \
                mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)), \
                mock.patch("llm.turns._record_thoughts"), \
                mock.patch("core.history.add_message", side_effect=lambda who, text, **k: kept.update({who: k})), \
                mock.patch("core.history.save"), mock.patch("core.history.maybe_summarize"), \
                mock.patch("core.transcript.add"), mock.patch("training.dataset.note_turn"), \
                mock.patch("mind.longterm.extract_in_background"):
            import llm

            answer = llm.ask(self.ASKED, "fake", remember=True)
        return answer, notes, ran, [x["name"] for x in kept["assistant"]["tools"]]

    def test_the_claim_is_checked_after_a_send_back_too(self):
        answer, notes, ran, kept = self.turn((["check_email"], "Your inbox is empty."), (["send_email"], "Sent to her now."))
        self.assertEqual(ran, ["check_email", "send_email"])
        self.assertEqual(len(notes), 2)
        self.assertIn("do anything else", notes[0])              # the whole of what was asked, not one tool
        self.assertIn("nothing this turn sent an email", notes[1])
        self.assertTrue(answer.endswith("Sent to her now."))
        self.assertEqual(kept, ["check_email", "send_email"])    # history keeps every pass's calls

    def test_done_in_one_go_or_owned_up_isnt_sent_back_again(self):
        _answer, notes, ran, _kept = self.turn((["check_email", "send_email"], "Inbox empty, and it's sent."))
        self.assertEqual((ran, len(notes)), (["check_email", "send_email"], 1))
        _answer, notes, ran, _kept = self.turn((["check_email"], "The email to LumenLight isn't sent yet, I don't have the address."))
        self.assertEqual((ran, len(notes)), (["check_email"], 1))

    def test_never_more_than_once(self):
        _answer, notes, ran, _kept = self.turn((["check_email"], "Your inbox is empty."), ([], "It checks out."))
        self.assertEqual((ran, len(notes)), (["check_email"], 2))


class WholeTurn(unittest.TestCase):
    def turn(self, thinking, answer, exchanges=()):
        from core import turnctx

        sent = []

        def rounds(payload, model, on_text, on_sentence):
            turns._last_raw["thinking"].append({"text": thinking, "called": []})
            turns._last_raw["exchanges"] = list(exchanges)
            return answer

        def follow(payload, base, answer, model, on_text, on_sentence, prefix, nudge, take=False):
            sent.append(nudge)
            return answer + "\n\n(looked: an empty plaza)"

        with turnctx.begin(source=None), \
                mock.patch("llm.turns._adaptive_on", return_value=False), \
                mock.patch("llm.turns._tool_rounds", side_effect=rounds), \
                mock.patch("llm.turns._follow_through", side_effect=follow), \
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

            answer = llm.ask("keep going take a look around", "fake", remember=True)
        return answer, sent

    def test_she_is_sent_to_call_it(self):
        answer, sent = self.turn(THINKING, MADE_UP)
        self.assertEqual(len(sent), 1)
        self.assertIn("city__realiti_look", sent[0])
        self.assertIn("go by what your tools really showed", sent[0])
        self.assertTrue(answer.endswith("(looked: an empty plaza)"))

    def test_a_turn_that_did_call_is_left_alone(self):
        _answer, sent = self.turn(THINKING, MADE_UP, [{"name": "city__realiti_look", "arguments": "{}",
                                                        "result": "plaza"}])
        self.assertEqual(sent, [])

    def test_switched_off_with_follow_through(self):
        with mock.patch("config.FOLLOW_THROUGH", False, create=True):
            _answer, sent = self.turn(THINKING, MADE_UP)
        self.assertEqual(sent, [])


class Commands(unittest.TestCase):
    def run_cmd(self, text):
        import commands
        import ui

        said = []
        with mock.patch.object(ui, "add_message", side_effect=lambda role, t: said.append(t)):
            done = commands._handle(text)
        return done, said

    def setUp(self):
        for p in (mock.patch.object(config, "MCP_SERVERS", {}),
                  mock.patch.object(mcpclient, "reload_servers", return_value=""),
                  mock.patch.dict(mcpclient._servers, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def test_mcp_with_a_name_shows_that_server(self):
        config.MCP_SERVERS["city"] = {"url": "https://city.example/mcp?k=1", "headers": {"A": "SECRET"},
                                      "prompt": "The city is REALITI."}
        tool = mock.Mock(description="look around")
        tool.name = "realiti_look"
        mcpclient._servers["city"] = {"session": object(), "tools": [tool], "only": set(), "skip": set(),
                                      "approve": False, "error": ""}
        done, said = self.run_cmd("/mcp city")
        self.assertTrue(done)
        self.assertIn("city: connected", said[0])
        self.assertIn("https://city.example/mcp", said[0])
        self.assertIn("realiti_look - look around", said[0])
        self.assertNotIn("SECRET", said[0])
        self.assertNotIn("k=1", said[0])

    def test_mcp_name_on_off_and_unknown(self):
        config.MCP_SERVERS["city"] = {"url": "https://city.example/mcp"}
        with mock.patch("core.connections.switch", return_value=(True, "Connecting city...")) as sw:
            self.assertEqual(self.run_cmd("/mcp city on")[1], ["Connecting city..."])
        sw.assert_called_once_with("server:city", True)
        done, said = self.run_cmd("/mcp nope")
        self.assertTrue(done)
        self.assertIn("No MCP server called nope", said[0])

    def test_a_commands_name_with_words_it_doesnt_know_isnt_sent_to_her(self):
        done, said = self.run_cmd("/thoughts please now")
        self.assertTrue(done)
        self.assertIn("doesn't take", said[0])
        self.assertFalse(self.run_cmd("/home/ryan/notes.txt what's in here?")[0])   # a path: hers
        self.assertFalse(self.run_cmd("/nosuchthing hello")[0])


if __name__ == "__main__":
    unittest.main()
