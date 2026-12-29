"""The exchange reading as a JSON schema where the model server holds one,
the plain six-field line where it doesn't (mind/mood/appraise.py _ask).

    python -m unittest tests.test_appraise_json
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from mind.mood import appraise  # noqa: E402

FEELINGS = ["laughing", "playful", "touched"]


class Reply:
    def __init__(self, content, status=200):
        self.status_code, self.content = status, content

    def json(self):
        return {"choices": [{"message": {"content": self.content}}]}


def answer(**kw):
    d = {"affection": 1, "energy": "+", "warmth": "=", "feeling": "playful", "flirt": 2, "heavy": "normal"}
    d.update(kw)
    return json.dumps(d)


class Structured(unittest.TestCase):
    def setUp(self):
        appraise._structured["ok"] = True
        self.sent = []
        p = mock.patch("mind.mood.appraise.moods", return_value={"feelings": {f: {} for f in FEELINGS}})
        p.start()
        self.addCleanup(p.stop)

    def ask(self, *replies):
        replies = list(replies)

        def post(url, headers=None, json=None, timeout=None):
            self.sent.append(json)
            return replies.pop(0)

        with mock.patch("requests.post", post):
            return appraise._ask(appraise._APPRAISE_PROMPT, "oops sorry dear, please take off your dress", "hehe", "m")

    def test_asked_with_the_schema_and_read_as_the_line(self):
        line = self.ask(Reply(answer()))
        self.assertEqual(line, "1 + = playful 2 normal")
        body = self.sent[0]
        self.assertEqual(body["response_format"]["type"], "json_schema")
        schema = body["response_format"]["json_schema"]["schema"]
        self.assertEqual(schema["properties"]["feeling"]["enum"], ["none"] + FEELINGS)
        self.assertEqual(schema["properties"]["flirt"]["enum"], [-1, 0, 1, 2, "done"])
        self.assertIn("Answer in JSON", body["messages"][0]["content"])
        self.assertNotIn("one line of six fields", body["messages"][0]["content"])

    def test_the_line_that_read_as_put_off_now_reads_as_flirting(self):
        """2026-12-10: '1 3 = playful 2 -1 normal' became put off. As JSON the
        flirt can only be the flirt."""
        line = self.ask(Reply(answer()))
        self.assertEqual(appraise._parse_appraisal(line, FEELINGS), (1, 1, 0, "playful", 2))

    def test_put_off_still_reads_as_put_off(self):
        line = self.ask(Reply(answer(affection=0, energy="=", feeling="none", flirt=-1)))
        self.assertEqual(appraise._parse_appraisal(line, FEELINGS)[4], -1)

    def test_a_finish_comes_through_as_done(self):
        line = self.ask(Reply(answer(affection=1, energy="=", feeling="none", flirt="done")))
        self.assertEqual(appraise._parse_appraisal(line, FEELINGS)[4], 3)

    def test_the_heaviness_still_comes_through(self):
        line = self.ask(Reply(answer(heavy="rough")))
        self.assertEqual(appraise._parse_heaviness(line), "rough")

    def test_a_server_that_refuses_the_schema_gets_the_plain_line_from_then_on(self):
        line = self.ask(Reply("bad request", status=400), Reply("1 + = playful 2 normal"))
        self.assertEqual(line, "1 + = playful 2 normal")
        self.assertNotIn("response_format", self.sent[1])
        self.assertIn("one line of six fields", self.sent[1]["messages"][0]["content"])
        self.assertFalse(appraise._structured["ok"])
        self.sent.clear()
        self.ask(Reply("0 = = none 0 normal"))
        self.assertEqual(len(self.sent), 1)                     # not tried again
        self.assertNotIn("response_format", self.sent[0])

    def test_a_reply_that_isnt_the_json_falls_back(self):
        line = self.ask(Reply("2 + = laughing 1 normal"), Reply("2 + = laughing 1 normal"))
        self.assertEqual(line, "2 + = laughing 1 normal")
        self.assertFalse(appraise._structured["ok"])

    def test_a_thinking_block_before_the_json_is_fine(self):
        self.assertEqual(appraise._as_line("<think>hmm</think>\n" + answer()), "1 + = playful 2 normal")

    def test_out_of_range_values_are_not_a_reading(self):
        for bad in (answer(flirt=5), answer(energy="?"), answer(heavy="meh"), answer(affection=9), "{}", "nope"):
            self.assertIsNone(appraise._as_line(bad), bad)

    def test_nobody_is_a_she(self):
        """The avatar can be anyone: the assistant goes by its name. /mood check still has the wording before that."""
        words = r"(?i)\b(she|her|hers|he|him|his)\b"
        filled = lambda t: t.format(name="Rex", user="Sam", them="them", their="their", said="hi", answer="hi", feelings="happy")
        self.assertNotRegex(filled(appraise._APPRAISE_PROMPT), words)
        self.assertIn("leaves Rex's energy", filled(appraise._APPRAISE_PROMPT))
        self.assertIn("leaves her energy", filled(appraise._BEFORE_PROMPT))
        for prompt in (appraise._APPRAISE_PROMPT, appraise._BEFORE_PROMPT):
            self.assertNotIn("<", prompt)
            self.assertIn(appraise._LINE_ASK, prompt)                  # both asked the same way


if __name__ == "__main__":
    unittest.main()
