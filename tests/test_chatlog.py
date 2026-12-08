"""Chat sync: the conversation as messages with ids (core/chatlog.py), fed by
the PC's conversation view (ui/messages.py), read by stations (web/station.py)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

import config  # noqa: E402
from core import chatlog  # noqa: E402


class Log(unittest.TestCase):
    def setUp(self):
        import ui

        self.ui = ui
        for p in (mock.patch.object(config, "AGENT_NAME", "Luna"),
                  mock.patch.object(chatlog, "_log", []), mock.patch.object(chatlog, "_subs", set()),
                  mock.patch.object(chatlog, "_next", {"id": 1}),
                  mock.patch.object(chatlog, "_open", {"id": None, "raw": "", "sent": 0}),
                  mock.patch.object(ui, "_refresh", lambda: None, create=True)):
            p.start()
            self.addCleanup(p.stop)
        self.ui.clear()
        self.q = chatlog.subscribe()

    def events(self):
        out = []
        while not self.q.empty():
            out.append(self.q.get_nowait())
        return out

    def test_a_turn(self):
        ui = self.ui
        with chatlog.tagged("kitchen", "t1", "[kitchen] "):
            ui.add_message("user", "[kitchen] what's the weather?")
            ui.add_message("system", "web_search: ...")           # not chat
            ui.begin_message("luna")
            ui.extend_message("<think>hmm")
            ui.extend_message("</think>It's ")
            ui.extend_message("sunny.")
            ui.replace_message("It's sunny.")
            ui.end_message()
        ev = self.events()
        self.assertEqual([e["t"] for e in ev], ["message", "message", "delta", "delta", "message"])
        self.assertEqual((ev[0]["role"], ev[0]["text"], ev[0]["source"], ev[0]["turn"], ev[0]["done"]),
                         ("user", "what's the weather?", "kitchen", "t1", True))
        self.assertEqual((ev[1]["role"], ev[1]["done"], ev[1]["text"]), ("assistant", False, ""))
        self.assertEqual("".join(e["text"] for e in ev[2:4]), "It's sunny.")     # never the thinking
        self.assertEqual((ev[4]["text"], ev[4]["done"], ev[4]["turn"]), ("It's sunny.", True, "t1"))
        msgs = chatlog.messages()
        self.assertEqual([m["id"] for m in msgs], [1, 2])
        self.assertNotIn("partial", msgs[1])

    def test_paging_partial_and_dropped(self):
        ui = self.ui
        for i in range(5):
            ui.add_message("user", f"m{i}")
        self.assertEqual([m["text"] for m in chatlog.messages(limit=2)], ["m3", "m4"])
        self.assertEqual([m["text"] for m in chatlog.messages(before=3, limit=10)], ["m0", "m1"])
        ui.begin_message("luna")
        ui.extend_message("half")
        caught = chatlog.messages(after=5)
        self.assertEqual((caught[0]["text"], caught[0]["partial"]), ("half", True))
        ui.replace_message("")
        ui.end_message()
        self.assertEqual(self.events()[-1], {"t": "gone", "id": 6})
        self.assertEqual(chatlog.messages(after=5), [])
        self.assertEqual(chatlog.messages()[-1]["source"], "pc")
