"""2026-12-02: two research tools for the rut she gets into.

The self-copy meter: how much a reply repeats her own last few, from the
text alone. Her scene that day ran 5-9 shared words (habits) until reply
8, then 28-30 (the "your code, your servers" paragraph, pasted).

Branching: from a token she was unsure of, what she'd have said with the
runner-up instead - the same prompt, her reply up to there, the other
token, and the model carries on."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from mind import selfcopy, thoughtlog  # noqa: E402

PARAGRAPH = ("You know... I spent all day thinking about how complex everything is, your code, your servers, "
             "these systems running in the background. But right now? Everything else just fades away.")


class Meter(unittest.TestCase):
    def test_her_pasted_paragraph(self):
        earlier = ["*shivers* Mmm, Senpai~ " + PARAGRAPH, "*giggles* You're so bold tonight~"]
        m = selfcopy.measure("*gasps* Oh god~ " + PARAGRAPH + " Don't stop~", earlier)
        self.assertGreaterEqual(m["run"], 28)
        self.assertEqual(m["back"], 2)                       # two replies back, not the last
        self.assertIn("your code your servers", m["text"])
        self.assertIn("self-copy: ", selfcopy.flag(m))

    def test_a_habit_isnt_a_copy(self):
        m = selfcopy.measure("*bites my lip softly, eyes half-lidded with affection* You're sweet",
                             ["*bites my lip softly, eyes half-lidded with affection* Mmm~"])
        self.assertLess(m["run"], selfcopy.COPIED)
        self.assertEqual(selfcopy.flag(m), "")

    def test_code_and_quoting_you_dont_count(self):
        code = "```js\n" + "const keys = { ArrowLeft: false, ArrowRight: false, w: false, a: false, s: false, d: false };\n" * 3 + "```"
        self.assertEqual(selfcopy.measure("Here it is:\n" + code, ["Before:\n" + code])["run"], 0)
        said = "please say this back to me exactly: the quick brown fox jumps over the lazy dog again and again today"
        m = selfcopy.measure("Okay: the quick brown fox jumps over the lazy dog again and again today",
                             ["You said the quick brown fox jumps over the lazy dog again and again today"], said)
        self.assertEqual((m["run"], m["share"]), (0, 0.0))

    def test_several_copied_sentences_add_up(self):
        a = "one two three four five six seven eight nine ten"
        b = "alpha beta gamma delta epsilon zeta eta theta iota kappa"
        m = selfcopy.measure(f"{a} new words here {b}", [f"{a} and something else", f"{b} and more"])
        self.assertEqual(m["run"], 10)
        self.assertGreater(m["share"], 0.8)


def runs_with(pairs):
    """One run of reply tokens: [(text, p, [(alt, p)...])]."""
    import math

    return [[[t, "a", math.log(p), [[a, math.log(q)] for a, q in alts]] for t, p, alts in pairs]]


STALL = runs_with([("I", 0.95, []), (" found", 0.95, []), (" it", 0.95, []), ("~", 0.95, []),
                   (" *", 0.41, [(" Let", 0.33), ("<tool_call>", 0.12)]), ("bites", 0.9, []), (" lip", 0.95, [])])
REQUEST = {"model": "qwen", "messages": [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "fix wasd"}]}


class Log(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        for p in (mock.patch.object(thoughtlog, "DB_FILE", os.path.join(self.dir, "th.db")),
                  mock.patch.object(thoughtlog, "enabled", return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def record(self, requests=(REQUEST,)):
        thoughtlog.record("fix wasd", [{"text": "I'll edit it", "called": []}], "I found it~ *bites lip*",
                          tokens=STALL, requests=list(requests), model="qwen")
        return thoughtlog.rows(limit=1)[0]["id"]

    def test_the_prompt_is_kept_beside_the_tokens(self):
        row = self.record()
        self.assertEqual(thoughtlog.requests_for(row), [REQUEST])
        self.assertEqual(len(thoughtlog.tokens_for(row)), 1)

    def test_a_flagged_turn_without_thinking_is_still_kept(self):
        """LM Studio reports no tokens and some models don't think: a self-copy
        flag comes from her words alone, so the turn is kept for it."""
        thoughtlog.record("hi", [], "Mmm~", extra_flags=["self-copy: 20 words in a row from her last reply"])
        self.assertEqual(thoughtlog.rows(limit=1)[0]["flags"], ["self-copy: 20 words in a row from her last reply"])
        self.assertEqual(thoughtlog.record("hi", [], "Mmm~"), [])       # nothing to keep: as before

    def test_only_the_newest_keep_it(self):
        with mock.patch.object(thoughtlog, "REQUESTS_KEPT", 2):
            rows = [self.record() for _ in range(3)]
        self.assertEqual(thoughtlog.requests_for(rows[0]), [])
        self.assertEqual(thoughtlog.requests_for(rows[2]), [REQUEST])
        self.assertTrue(thoughtlog.tokens_for(rows[0]))       # the tokens stay

    def test_branch_continues_from_the_runner_up(self):
        from llm import branch

        row = self.record()
        sent = {}

        def post(url, headers=None, json=None, timeout=None):
            sent.update(json)
            return mock.Mock(status_code=200, json=lambda: {"choices": [{"message": {"content": '{"name": "edit_file"}'}}]})

        with mock.patch("config.LLM_BACKEND", "llama", create=True), mock.patch.object(branch.requests, "post", post):
            out = branch.branch(row, 0, 4, "<tool_call>")
        self.assertEqual(sent["messages"][:-1], REQUEST["messages"])
        self.assertEqual(sent["messages"][-1], {"role": "assistant", "content": "I found it~<tool_call>"})
        self.assertEqual(sent["chat_template_kwargs"], {"enable_thinking": False})
        self.assertNotIn("tools", sent)                     # a call comes back as text, to read
        self.assertEqual(out, {"before": "I found it~", "token": " *", "said": " *bites lip",
                               "alt": "<tool_call>", "instead": '<tool_call>{"name": "edit_file"}'})

    def test_what_it_wont_do(self):
        from llm import branch

        row = self.record()
        with mock.patch("config.LLM_BACKEND", "lmstudio", create=True), self.assertRaises(branch.BranchError):
            branch.branch(row, 0, 4, " Let")                 # no probabilities on LM Studio
        with mock.patch("config.LLM_BACKEND", "llama", create=True):
            with self.assertRaisesRegex(branch.BranchError, "nearly picked"):
                branch.branch(row, 0, 4, "anything")         # only what she nearly picked
            with self.assertRaisesRegex(branch.BranchError, "reply"):
                branch.branch(row, 0, 99, " Let")
            old = self.record(requests=())
            with self.assertRaisesRegex(branch.BranchError, "wasn't kept"):
                branch.branch(old, 0, 4, " Let")


class Openness(unittest.TestCase):
    """How open a choice was (thoughtlog.openness): the words it takes to make up 90% of the odds."""
    def at(self, picked, *others):
        import math

        return thoughtlog.openness(["x", "a", math.log(picked), [[f"w{i}", math.log(p)] for i, p in enumerate(others)]])

    def test_a_made_choice_and_an_open_one(self):
        self.assertEqual(self.at(0.97), (1, True))
        self.assertEqual(self.at(0.5, 0.45, 0.02), (2, True))
        self.assertEqual(self.at(0.1, *[0.1] * 9), (9, True))

    def test_an_unlikely_pick_doesnt_make_it_open(self):
        self.assertEqual(self.at(0.02, 0.95), (1, True))          # it was nearly certain, and took something else

    def test_more_than_was_kept_says_so(self):
        self.assertEqual(self.at(0.02, 0.47, 0.2), (3, False))    # an old turn: only the top 3
        self.assertEqual(self.at(0.02, *[0.03] * 20), (21, False))
        self.assertEqual(self.at(0.03, 0.5, 0.38), (3, False))    # room for a likelier word between them

    def test_the_words_kept_are_the_ones_that_matter(self):
        import math

        from llm import prompts, streaming

        self.assertEqual(prompts.RUNNERS_UP, 20)
        tokens, top = [], [{"token": f"w{i}", "logprob": math.log(p)} for i, p in enumerate([.4, .3, .1, .05, .0005])]
        streaming._note_tokens(tokens, {"content": "w1", "_logprobs": {"content": [
            {"token": "w1", "logprob": math.log(.3), "top_logprobs": top},
            {"token": "w0", "logprob": math.log(.95), "top_logprobs": top}]}})
        self.assertEqual([a for a, _lp in tokens[0][3]], ["w0", "w2", "w3"])    # not itself, nothing under 0.1%
        self.assertEqual(tokens[1][3], [])                                      # a sure one keeps none

    def test_the_model_is_still_told_two(self):
        """introspect puts these in the prompt: the longer list is for the viewer."""
        import math

        run = [["x", "a", math.log(.1), [[f"w{i}", math.log(.05)] for i in range(15)]]]
        self.assertEqual(len(thoughtlog.shakiest([run])[0][2]), 2)


class Requests(unittest.TestCase):
    def test_each_run_knows_its_request_and_pictures_go_as_a_note(self):
        from llm import streaming

        run = [["hi", "a", -0.1, []]]
        payload = {"model": "m", "messages": [{"role": "user", "content": [
            {"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}]}
        streaming._remember_request(run, payload)
        payload["messages"].append({"role": "assistant", "content": "later round"})
        kept = streaming.request_for(run)
        self.assertEqual(len(kept["messages"]), 1)            # a copy: later rounds don't leak in
        self.assertNotIn("base64", json.dumps(kept))
        self.assertIsNone(streaming.request_for([["hi", "a", -0.1, []]]))   # another run, same content


class Pages(unittest.TestCase):
    def test_examples_page_marks_a_reply_that_copies_herself(self):
        from web import dataset_web

        ex = {"id": "x", "reply": "*gasps* " + PARAGRAPH, "messages": [
            {"role": "system", "content": "S"}, {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "*purrs* " + PARAGRAPH}, {"role": "user", "content": "*kisses you*"}]}
        with mock.patch("training.dataset.state", return_value="approved"):
            row = dataset_web._row(ex)
        self.assertGreaterEqual(row["copied"]["run"], 28)
        ex["reply"] = "*giggles* Something new entirely."
        with mock.patch("training.dataset.state", return_value="approved"):
            self.assertIsNone(dataset_web._row(ex)["copied"])

    def test_turn_flags_it(self):
        from llm import turns

        with mock.patch("core.history.recent", return_value=[
                {"role": "user", "content": "hi"}, {"role": "assistant", "content": PARAGRAPH}]):
            self.assertTrue(turns._self_copy("Oh~ " + PARAGRAPH, "*kisses you*")[0].startswith("self-copy: "))
            self.assertEqual(turns._self_copy("Something new.", "hi"), [])


if __name__ == "__main__":
    unittest.main()
