"""You asked her to remember something and she didn't call remember_fact: the extractor
(mind/longterm.py) writes it down instead, and says on screen what became of it.

2026-12-25: "no i just wanted you to remember that detail" got NONE. It was told to be strict and
skip chit-chat, and the detail was two messages up, which it wasn't shown."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401
from tests.facts_tmp import use_temp_facts  # noqa: E402


def msg(role, text, ago=1):
    return {"role": role, "content": text,
            "timestamp": (datetime.now() - timedelta(minutes=ago)).isoformat(timespec="seconds")}


CHAT = [msg("user", "that outfit is my favorite"), msg("assistant", "*I glance at my nightgown* This one?"),
        msg("user", "the cherry clothing is my favorite on you"), msg("assistant", "Oh...")]
ASK = "no i just wanted you to remember that detail"


class Asked(unittest.TestCase):
    def setUp(self):
        use_temp_facts(self, tempfile.mkdtemp())
        import config
        from core import logbook
        from mind import factstore, forgetting, longterm
        self.store, self.lt = factstore, longterm
        self.shown, self.prompts = [], []
        for target, name, value in ((longterm, "_guest", lambda: None), (longterm, "_announce", lambda: None),
                                    (config, "USER_NAME", "Ryan"), (config, "AGENT_NAME", "Luna"),
                                    (forgetting, "_names", lambda: {"ryan", "luna"}),
                                    (logbook, "info", lambda *a: None)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def ask(self, reply, text=ASK, before=(), asked=True):
        def answer(model, prompt):
            self.prompts.append(prompt)
            if isinstance(reply, Exception):
                raise reply
            return reply

        with mock.patch.object(self.lt, "_ask_extractor", answer), \
                mock.patch("ui.add_message", lambda who, line: self.shown.append(line)):
            self.lt._extract_fact("m", text, "I'll remember.", asked, self.lt.just_before(list(before)))
        return self.shown[-1] if self.shown else ""

    def test_it_sees_what_that_is(self):
        out = self.ask("NEW | taste | Ryan's favorite outfit on Luna is the cherry one", before=CHAT)
        told = self.prompts[0]
        self.assertIn("User: the cherry clothing is my favorite on you", told)
        self.assertLess(told.index("the cherry clothing"), told.index(ASK))
        self.assertIn("call the user Ryan, and the assistant Luna", told)
        for old in ("Be strict", "chit-chat", "When in doubt"):
            self.assertNotIn(old, told)
        self.assertEqual(out, "Saved to memory: Ryan's favorite outfit on Luna is the cherry one")
        self.assertEqual(self.store.active_facts(), ["Ryan's favorite outfit on Luna is the cherry one"])
        self.assertTrue(self.store.is_sure(1))

    def test_not_asked_is_as_it_was(self):
        self.assertEqual(self.ask("NONE", asked=False, before=CHAT), "")
        self.assertIn("Be strict", self.prompts[0])
        self.assertIn("When in doubt, reply NONE.\n\nUser: " + ASK, self.prompts[0])
        self.assertNotIn("cherry", self.prompts[0])

    def test_what_isnt_shown_to_it(self):
        old = [msg("user", "an old thing", 500), msg("user", "(started the app)"), msg("assistant", "Welcome back!"),
               msg("user", "(whispers) the blue one"), msg("user", "[Dax] I like trains"), msg("user", "x" * 900)]
        lines = self.lt.just_before(old)
        self.assertEqual(lines[:2], ["User: (whispers) the blue one", "Dax: I like trains"])
        self.assertLess(len(lines[2]), 420)
        self.assertEqual(len(lines), 3)
        self.assertEqual(len(self.lt.just_before([msg("user", str(i)) for i in range(20)])), self.lt.BEFORE)
        self.ask("NONE", before=())
        self.assertNotIn("The conversation just before", self.prompts[0])

    def test_you_always_hear_what_became_of_it(self):
        for reply in ("NONE", "", "OK | sure | will do", ConnectionError("down"), "NEW | x | " + "long " * 80,
                      "NEW | x | *giggles* Of course, Daddy~"):
            self.assertTrue(self.ask(reply).startswith("Not saved to memory: "), (reply, self.shown[-1]))
        self.assertEqual(self.store.active_facts(), [])
        self.ask("NEW | pets | Ryan has a cat")
        self.assertEqual(self.ask("NEW | pets | Ryan has a cat"), "Already in memory: Ryan has a cat")
        self.assertEqual(self.ask("REPLACE | Ryan has a cat | Ryan has two cats"), "Saved to memory: Ryan has two cats")
        self.assertEqual(self.store.active_facts(), ["Ryan has two cats"])

    WIKI = "https://github.com/fswolf/luna-local-agent/wiki"
    LOOK = f"remember that you can look up information on your self at {WIKI}"

    def test_a_link_says_what_its_for(self):
        whole = f"Luna can look up information about herself at {self.WIKI}"
        for bare in (f"NEW | wiki | {self.WIKI}", f"NEW | wiki | Link: {self.WIKI} | since 2026", self.WIKI, f"<{self.WIKI}>"):
            self.prompts.clear()
            self.store.active_facts() and self.store.remove(whole)
            replies = iter([bare, f"NEW | wiki | {whole}"])
            with mock.patch.object(self.lt, "_ask_extractor", lambda m, p: self.prompts.append(p) or next(replies)), \
                    mock.patch("ui.add_message", lambda who, line: self.shown.append(line)):
                self.lt._extract_fact("m", self.LOOK, "Okay!", True)
            self.assertEqual(self.shown[-1], f"Saved to memory: {whole}", bare)
            self.assertNotIn("You wrote only this link", self.prompts[0])
            self.assertIn("You wrote only this link", self.prompts[1])
            self.assertEqual(self.store.active_facts(), [whole])

    def test_a_link_twice_isnt_kept(self):
        self.assertIn("Not saved to memory: it's only a link", self.ask(f"NEW | wiki | {self.WIKI}", text=self.LOOK))
        self.assertEqual(len(self.prompts), 2)                       # once more, not for ever
        self.ask(f"NEW | wiki | {self.WIKI}", asked=False)
        self.assertEqual(len(self.prompts), 3)                       # not asked for: just not kept
        self.assertEqual(self.store.active_facts(), [])

    def test_her_own_tool_is_told_too(self):
        import tools.memory as tm
        self.assertIn("say what the link is for", tm._remember_fact(self.WIKI))
        for fine in ("Ryan's Unraid dashboard is at http://192.168.0.98/Dashboard", f"Luna's wiki: {self.WIKI}",
                     "Ryan runs BTCPay Server at http://192.168.0.186:49392", "\u041c\u043e\u0439 \u0441\u0430\u0439\u0442 https://imbored.me"):
            self.assertTrue(tm._remember_fact(fine).startswith("Saved"), fine)

    def test_a_command_with_a_pipe_in_it_is_kept_whole(self):
        fact = "Ryan checks disk space with df -h | sort -k5"
        self.assertEqual(self.ask(f"NEW | shell | {fact}"), f"Saved to memory: {fact}")

    def test_the_thread_breaking_is_said_too(self):
        from core import logbook
        with mock.patch.object(self.lt, "_extract_fact", side_effect=OSError("locked")), \
                mock.patch.object(logbook, "exception", lambda *a: None), \
                mock.patch("ui.add_message", lambda who, line: self.shown.append(line)), \
                mock.patch.object(self.lt.threading, "Thread", lambda target, daemon: mock.Mock(start=target)):
            self.lt.extract_in_background("m", ASK, "a", asked=True)
            self.lt.extract_in_background("m", "hi", "a")
        self.assertEqual(len(self.shown), 1)
        self.assertIn("something went wrong", self.shown[0])

    def test_a_forgotten_fact_only_comes_back_when_you_say_it(self):
        self.lt.add_fact("Ryan works at the bakery")
        with mock.patch("mind.forgetting.threading.Thread"):
            self.lt.forget_fact("bakery")
        back = "NEW | work | Ryan works at the bakery"
        self.assertIn("you asked for this to be forgotten", self.ask(back, before=[msg("user", "I work at the bakery")]))
        self.assertEqual(self.store.active_facts(), [])
        self.assertIn("Saved", self.ask(back, text="remember I work at the bakery"))
        self.assertEqual(self.store.active_facts(), ["Ryan works at the bakery"])


if __name__ == "__main__":
    unittest.main()
