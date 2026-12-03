"""2026-12-02: "how do I extract an .mdf file?" was routed without Web and
she made the answer up. Two causes: the turn's words went to the embedding
model with the memory search's task ("retrieve remembered facts about the
user"), and Web's tools describe news and prices, not how-to questions."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from mind import embedmem  # noqa: E402
from tools import routing  # noqa: E402

QWEN = "Instruct: Given something the user just said, retrieve remembered facts\nQuery: "


class Task(unittest.TestCase):
    def setUp(self):
        embedmem._queries.clear()
        self.sent = []
        p = mock.patch.object(embedmem, "_embed", lambda texts: self.sent.extend(texts) or [[1.0, 0.0]] * len(texts))
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(embedmem._queries.clear)

    def test_routing_asks_for_tools(self):
        with mock.patch("config.EMBED_QUERY_PREFIX", QWEN):
            embedmem._query_vector("how do I extract an mdf", routing.ROUTE_INSTRUCT)
            embedmem._query_vector("how do I extract an mdf")          # memory search: its own task
        self.assertEqual(self.sent, [routing.ROUTE_INSTRUCT + "how do I extract an mdf",
                                     QWEN + "how do I extract an mdf"])

    def test_a_model_without_instructions_gets_what_you_set(self):
        with mock.patch("config.EMBED_QUERY_PREFIX", ""):
            embedmem._query_vector("hi", routing.ROUTE_INSTRUCT)
        with mock.patch("config.EMBED_QUERY_PREFIX", "query: "):
            embedmem._query_vector("hi", routing.ROUTE_INSTRUCT)
        self.assertEqual(self.sent, ["hi", "query: hi"])

    def test_routing_passes_its_task(self):
        seen = {}

        def rank(query, docs, instruct=None):
            seen["instruct"] = instruct
            return None

        with mock.patch("mind.embedmem.rank", rank):
            routing._meaning("hi", {"Web": "Web."})
        self.assertEqual(seen["instruct"], routing.ROUTE_INSTRUCT)


class Doc(unittest.TestCase):
    def test_web_says_it_answers_how_to_questions(self):
        entry = {"spec": {"function": {"description": "Search the web for current information. More."}}}
        doc = routing._doc("Web", [entry])
        self.assertTrue(doc.startswith("Web. Looking things up: how to do something"))
        self.assertIn("Search the web for current information", doc)
        self.assertEqual(routing._doc("Math", [entry]), "Math. Search the web for current information")


class Jobs(unittest.TestCase):
    """2026-12-03: "once a month, on the 1st at 4am, run the nuc-update.sh
    script" went to set_reminder twice."""

    def test_jobs_say_they_run_scripts_on_a_schedule(self):
        doc = routing._doc("Jobs", [])
        self.assertIn("script", doc)
        self.assertIn("month", doc)

    def test_a_reminder_it_cant_read_points_at_schedule_job(self):
        from tools import reminders

        for fn in (reminders._set_reminder, reminders._set_task):
            out = fn("run nuc-update.sh", "once a month, on the 1st at 4am")
            self.assertIn("nothing was scheduled", out)
            self.assertIn("schedule_job", out)
            self.assertIn("0 4 1 * *", out)

if __name__ == "__main__":
    unittest.main()
