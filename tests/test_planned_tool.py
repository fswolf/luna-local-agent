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


class WholeTurn(unittest.TestCase):
    def turn(self, thinking, answer, exchanges=()):
        from core import turnctx

        sent = []

        def rounds(payload, model, on_text, on_sentence):
            turns._last_raw["thinking"].append({"text": thinking, "called": []})
            turns._last_raw["exchanges"] = list(exchanges)
            return answer

        def follow(payload, base, answer, model, on_text, on_sentence, prefix, nudge):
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
        self.assertIn("say so plainly", sent[0])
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
