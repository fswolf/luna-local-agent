"""The eval set (training/evalset.py) and scoring against it (training/evaluate.py):
items built from real turns and examples, proposals, every scorer, a run's
scorecard and the comparison of two. No model, no embedding server: their
answers are stand-ins.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from training import evalset, evaluate  # noqa: E402

HELD = "ex2"        # training/export.py held_back: one in ten ids, by hash; this one is held back
TRAINED = "ex1"     # and this one isn't


def call_msg(name, args):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def turn_requests(user="turn off the office light", name="home_control",
                  args=None, result="Office light: off"):
    args = args if args is not None else {"entity": "office light", "action": "off"}
    first = [{"role": "system", "content": "You are Luna."}, {"role": "user", "content": user}]
    second = first + [call_msg(name, args), {"role": "tool", "tool_call_id": "c1", "content": result}]
    return [{"model": "m", "messages": first, "tool_names": [name, "get_time"]},
            {"model": "m", "messages": second, "tool_names": [name, "get_time"]}]


def row(i=7, tools=("home_control",), flags=(), answer="Done, the office light is off.", user="turn off the office light"):
    return {"id": i, "timestamp": "2026-12-20T21:04:00", "source": "typed", "user_text": user,
            "answer": answer, "tools": list(tools), "flags": list(flags), "model": "qwen-9b", "starred": False}


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        for name, value in (("FOLDER", self.dir), ("ITEMS", os.path.join(self.dir, "items.jsonl")),
                            ("PROPOSED", os.path.join(self.dir, "proposed.jsonl")),
                            ("RESULTS", os.path.join(self.dir, "results"))):
            p = mock.patch.object(evalset, name, value)
            p.start()
            self.addCleanup(p.stop)


class ToolItems(Temp):
    def patch_log(self, r, requests):
        from mind import thoughtlog

        for p in (mock.patch.object(thoughtlog, "row", lambda i: r if i == r["id"] else None),
                  mock.patch.object(thoughtlog, "requests_for", lambda i: requests)):
            p.start()
            self.addCleanup(p.stop)

    def test_the_first_call_read_from_the_stored_requests(self):
        first, call = evalset._first_call(turn_requests())
        self.assertEqual(first["messages"][-1]["content"], "turn off the office light")
        self.assertEqual(call, {"name": "home_control", "args": {"entity": "office light", "action": "off"},
                                "result": "Office light: off"})
        self.assertEqual(evalset._first_call(turn_requests()[:1]), (None, None))     # no later round: no call seen

    def test_from_a_turn(self):
        self.patch_log(row(), turn_requests())
        ok, said = evalset.add_turn(7)
        self.assertTrue(ok)
        self.assertIn("home_control", said)
        item = evalset.items()[0]
        self.assertEqual((item["id"], item["kind"], item["tool_names"]), ("tool-7", "tool", ["home_control", "get_time"]))
        self.assertEqual(item["expected"]["args"]["entity"], "office light")
        self.assertFalse(evalset.add_turn(7)[0])                                       # once

    def test_not_from_a_turn_that_went_wrong(self):
        self.patch_log(row(flags=["tool failed: home_control"]), turn_requests())
        with self.assertRaisesRegex(evalset.Bad, "failed"):
            evalset.tool_item(7)
        self.patch_log(row(), turn_requests(result="Error: no such entity"))
        with self.assertRaisesRegex(evalset.Bad, "failed"):
            evalset.tool_item(7)
        self.patch_log(row(tools=()), turn_requests())
        with self.assertRaisesRegex(evalset.Bad, "didn't call"):
            evalset.tool_item(7)
        self.patch_log(row(), [])
        with self.assertRaisesRegex(evalset.Bad, "wasn't kept"):
            evalset.tool_item(7)


class RecallAndExamples(Temp):
    FACTS = ["Ryan's NAS is at 192.168.0.40", "Ryan likes purple", "Ryan streams on Fridays"]

    def setUp(self):
        super().setUp()
        from mind import longterm

        p = mock.patch.object(longterm, "get_facts", lambda: list(self.FACTS))
        p.start()
        self.addCleanup(p.stop)

    def test_recall_by_hand(self):
        item = evalset.recall_item("where's my NAS?", "NAS is at 192.168.0.40")
        self.assertEqual(item["fact"], self.FACTS[0])                                    # found from part of it
        with self.assertRaisesRegex(evalset.Bad, "no remembered fact"):
            evalset.recall_item("where's my NAS?", "the NAS is in the basement")

    def test_recall_from_a_turn_that_looked_it_up(self):
        reqs = turn_requests("what's the NAS address again?", "recall_facts", {"about": "nas address"},
                             "- " + self.FACTS[0] + "\n- " + self.FACTS[1])
        item = evalset._recall_from_turn(row(answer="Your NAS is at 192.168.0.40."), reqs)
        self.assertEqual((item["query"], item["fact"]), ("nas address", self.FACTS[0]))

    def test_examples_only_from_the_held_back_side(self):
        good = {"id": HELD, "kind": "gesture", "approved": True, "reply": "[hug] Welcome home!",
                "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "I'm home"}]}
        item = evalset.example_item(good)
        self.assertEqual((item["kind"], item["reply"]), ("gesture", "[hug] Welcome home!"))
        self.assertEqual(item["messages"][-1], {"role": "user", "content": "I'm home"})
        with self.assertRaisesRegex(evalset.Bad, "training side"):
            evalset.example_item(dict(good, id=TRAINED))
        with self.assertRaisesRegex(evalset.Bad, "corrected"):
            evalset.example_item(dict(good, kind="habit"))                                # a habit needs a /fix
        fixed = evalset.example_item(dict(good, kind="habit", reply="Welcome back.", original="Welcome home!!! 🎉🎉"))
        self.assertEqual(fixed["original"], "Welcome home!!! 🎉🎉")


class Proposals(Temp):
    def test_found_added_and_dropped(self):
        from mind import thoughtlog
        from training import dataset

        rows = [row(7), row(8, flags=["low confidence: 41%"]), row(9, tools=())]
        held = {"id": HELD, "kind": "gesture", "approved": True, "reply": "[wave] Hi!",
                "messages": [{"role": "user", "content": "hi"}]}
        with mock.patch.object(thoughtlog, "rows", lambda limit=50: rows), \
                mock.patch.object(thoughtlog, "row", lambda i: next(r for r in rows if r["id"] == i)), \
                mock.patch.object(thoughtlog, "requests_for", lambda i: turn_requests()), \
                mock.patch.object(dataset, "examples", lambda kind=None: [held, dict(held, id=TRAINED)]):
            self.assertEqual(evalset.propose(), 2)                       # turn 7 and the held-back example
            self.assertEqual(evalset.propose(), 0)                       # not twice
            self.assertEqual({p["id"] for p in evalset.proposed()}, {"tool-7", f"gesture-{HELD}"})
            self.assertTrue(evalset.accept("tool-7"))
            self.assertTrue(evalset.drop(f"gesture-{HELD}"))
            self.assertEqual(evalset.propose(), 0)                       # dropped: never again
        self.assertEqual([i["id"] for i in evalset.items()], ["tool-7"])
        self.assertEqual(evalset.counts()["proposed"], 0)
        self.assertTrue(evalset.remove("tool-7"))
        self.assertEqual(evalset.items(), [])


class Scorers(Temp):
    def tool_item(self, args=None):
        reqs = turn_requests()
        return {"id": "tool-7", "kind": "tool", "note": "turn off the office light", "messages": reqs[0]["messages"],
                "tool_names": ["home_control"],
                "expected": {"name": "home_control", "args": args or {"entity": "office light", "action": "off"}}}

    def score(self, message, item=None):
        spec = [{"type": "function", "function": {"name": "home_control", "parameters": {}}}]
        with mock.patch.object(evaluate, "_offered", return_value=spec), \
                mock.patch.object(evaluate, "_ask", return_value=(message, {"tools": spec})):
            return evaluate.score_tool(item or self.tool_item())

    def test_tool_calls(self):
        self.assertEqual(self.score(call_msg("home_control", {"entity": "Office Light", "action": "off"}))[0], 1.0)
        self.assertEqual(self.score(call_msg("home_control", {"entity": "kitchen light", "action": "off"}))[0], 0.5)
        self.assertEqual(self.score(call_msg("get_time", {}))[0], 0.0)
        self.assertEqual(self.score({"role": "assistant", "content": "Sure, done!"})[0], 0.0)
        with mock.patch.object(evaluate, "_offered", return_value=[]):
            score, _got, skipped = evaluate.score_tool(self.tool_item())
        self.assertIsNone(score)                                         # not available here: skipped, not a 0
        self.assertIn("isn't available", skipped)

    def test_argument_values(self):
        self.assertTrue(evaluate._same(5, "5.0"))
        self.assertTrue(evaluate._same(True, "true"))
        self.assertTrue(evaluate._same("  Office  Light", "office light"))
        self.assertFalse(evaluate._same(True, 1.5))
        self.assertFalse(evaluate._same("on", "off"))

    def test_routing(self):
        import tools

        with mock.patch.object(tools, "routed_groups", return_value={"Home", "Time"}), \
                mock.patch.object(tools, "group_of", return_value="Home"):
            self.assertEqual(evaluate.score_routing(self.tool_item())[0], 1.0)
        with mock.patch.object(tools, "routed_groups", return_value={"Web"}), \
                mock.patch.object(tools, "group_of", return_value="Home"):
            self.assertEqual(evaluate.score_routing(self.tool_item())[0], 0.0)
        with mock.patch.object(tools, "routed_groups", return_value=None):
            self.assertIsNone(evaluate.score_routing(self.tool_item())[0])

    def test_recall(self):
        from mind import longterm

        facts = [f"fact {i}" for i in range(20)]
        item = {"query": "q", "fact": "fact 5"}
        picks = {3: ["fact 5", "fact 1", "fact 2"], 10: ["fact 5"]}
        with mock.patch.object(longterm, "get_facts", lambda: facts), \
                mock.patch.object(longterm, "_relevant", lambda q, limit=None: picks[limit]):
            self.assertEqual(evaluate.score_recall(item)[0], 1.0)
            picks[3] = ["fact 1"]
            self.assertEqual(evaluate.score_recall(item)[0], 0.5)
            picks[10] = ["fact 1"]
            self.assertEqual(evaluate.score_recall(item)[0], 0.0)
        with mock.patch.object(longterm, "get_facts", lambda: facts[:8]):
            self.assertIsNone(evaluate.score_recall(item)[0])            # every fact is sent: nothing to pick
        with mock.patch.object(longterm, "get_facts", lambda: facts[6:]):
            self.assertIsNone(evaluate.score_recall(item)[0])            # forgotten since

    def test_gestures(self):
        import re

        tags = lambda text: set(re.findall(r"\[(\w+)\]", text or ""))
        item = {"messages": [], "reply": "[hug] Welcome home! [smile]"}
        with mock.patch.object(evaluate, "_gestures", tags):
            for said, want in (("[hug] Hey! [smile]", 1.0), ("[hug] Hey!", 2 / 3), ("Hey!", 0.0), ("[wave] Hey", 0.0)):
                with mock.patch.object(evaluate, "_ask", return_value=({"content": said}, {})):
                    self.assertAlmostEqual(evaluate.score_gesture(item)[0], want, places=3)
            with mock.patch.object(evaluate, "_ask", return_value=({"content": "Hey!"}, {})):
                self.assertEqual(evaluate.score_gesture(dict(item, reply="Welcome home!"))[0], 1.0)   # none, rightly

    def test_habit(self):
        from mind import embedmem

        vec = {"new": [1, 0], "good": [0.9, 0.1], "bad": [0, 1]}
        item = {"messages": [], "reply": "good", "original": "bad"}
        with mock.patch.object(evaluate, "_ask", return_value=({"content": "new"}, {})), \
                mock.patch.object(embedmem, "embed_fresh", lambda texts: [vec[t] for t in texts]):
            self.assertEqual(evaluate.score_habit(item)[0], 1.0)
            vec["new"] = [0, 1]
            self.assertEqual(evaluate.score_habit(item)[0], 0.0)
        with mock.patch.object(evaluate, "_ask", return_value=({"content": "new"}, {})), \
                mock.patch.object(embedmem, "embed_fresh", side_effect=OSError("down")):
            self.assertIsNone(evaluate.score_habit(item)[0])


class Runs(Temp):
    def test_a_run_and_the_comparison(self):
        evalset.add({"id": "tool-7", "kind": "tool", "note": "office light", "messages": [], "tool_names": [],
                     "expected": {"name": "home_control", "args": {}}})
        evalset.add({"id": "recall-1", "kind": "recall", "note": "nas", "query": "q", "fact": "f"})
        answers = {"tool": (1.0, "home_control({})", ""), "routing": (None, "", "no embedding server"),
                   "recall": (0.5, "picked in 10", "")}
        fake = {c: (lambda c: lambda item: answers[c])(c) for c in answers}
        with mock.patch.dict(evaluate.SCORERS, fake), mock.patch.object(evaluate, "model_name", return_value="qwen-9b"):
            path, first = evaluate.run("9B")
            self.assertTrue(os.path.exists(path))
            self.assertEqual(first["categories"]["tool"], {"score": 1.0, "n": 1, "skipped": 0})
            self.assertEqual(first["categories"]["routing"], {"score": None, "n": 0, "skipped": 1})
            self.assertIn("tool 100% of 1", evaluate.line(first))
            answers["tool"] = (0.0, "no tool call: Sure!", "")
            answers["recall"] = (1.0, "picked in 3", "")
            _path, second = evaluate.run("21B")
        d = evaluate.compare(first, second)
        self.assertEqual([(r["id"], r["was"], r["now"]) for r in d["worse"]], [("tool-7", 1.0, 0.0)])
        self.assertEqual([r["id"] for r in d["better"]], ["recall-1"])
        text = evaluate.describe_compare(first, second)
        self.assertIn("9B", text)
        self.assertIn("Worse on 1", text)
        self.assertEqual([c["label"] for _p, c in evaluate.cards()], ["9B", "21B"])   # in the order run, same second or not

    def test_not_twice_at_once_and_not_empty(self):
        with self.assertRaisesRegex(RuntimeError, "empty"):
            evaluate.run()
        evaluate._running.acquire()
        try:
            with self.assertRaisesRegex(RuntimeError, "already"):
                evaluate.run()
        finally:
            evaluate._running.release()


class Routing(unittest.TestCase):
    def test_the_choice_for_a_message_alone(self):
        from tools import routing

        pool = {f"t{i}": {"spec": {}, "description": ""} for i in range(10)}
        group = lambda n: ["Home", "Web", "Time", "Music", "Files", "Code", "Email", "Shell", "Help", "Memory"][int(n[1:])]
        scores = {"Home": 0.9, "Music": 0.8, "Web": 0.7, "Email": 0.1, "Time": 0.2, "Files": 0.65,
                  "Code": 0.05, "Shell": 0.3, "Help": 0.0, "Memory": 0.0}
        with mock.patch.object(routing, "_meaning", lambda q, docs: scores), \
                mock.patch.object(routing, "_doc", lambda g, e: g), \
                mock.patch.dict(routing._state["used"], {"Email": routing._state["turn"]}, clear=False):
            got = routing.groups_for("play some music in the office", pool, group)
        self.assertTrue({"Home", "Music", "Web"} <= got)                 # the best three
        self.assertNotIn("Email", got)                                   # used just now, but not sticky here
        with mock.patch.object(routing, "_meaning", lambda q, docs: None), \
                mock.patch.object(routing, "_doc", lambda g, e: g):
            self.assertIsNone(routing.groups_for("anything", pool, group))   # no embedding server: not routed


class StoredRequests(unittest.TestCase):
    def test_the_tools_offered_are_kept_with_a_request(self):
        from llm import streaming

        run = []
        streaming._remember_request(run, {"model": "m", "messages": [{"role": "user", "content": "hi"}],
                                          "tools": [{"type": "function", "function": {"name": "get_time"}}]})
        self.assertEqual(streaming.request_for(run)["tool_names"], ["get_time"])


class Page(Temp):
    def test_actions(self):
        from web import eval_web

        evalset.add({"id": "recall-1", "kind": "recall", "note": "nas", "query": "q", "fact": "the NAS is at .40"})
        code, _kind, body = eval_web.handle("GET", "/api", b"")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["items"][0]["detail"], "the NAS is at .40")
        post = lambda d: json.loads(eval_web.handle("POST", "/api", json.dumps(dict(d, key=eval_web.KEY)).encode())[2])
        self.assertEqual(eval_web.handle("POST", "/api", b'{"action": "remove", "id": "recall-1"}')[0], 403)
        self.assertTrue(post({"action": "remove", "id": "recall-1"})["ok"])
        out = post({"action": "remove", "id": "recall-1"})
        self.assertEqual((out["ok"], out["message"]), (False, "no such item"))
        self.assertFalse(post({"action": "run"})["ok"])                  # empty set: says so


if __name__ == "__main__":
    unittest.main()
