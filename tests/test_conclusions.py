"""Conclusions (mind/conclusions.py): what she works out about a person from
reading back their conversations while idle, marked said or inferred, with
the exchanges it came from. No model: the replies are written here.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

from tests.offline import FAKE  # noqa: F401  (first: no real servers)
from tests.facts_tmp import use_temp_facts


def ago(**kw):
    return (datetime.now() - timedelta(**kw)).isoformat(timespec="seconds")


def turns(*pairs, start=None):
    """Transcript entries: (said, answer) pairs a minute apart, from `start`."""
    at = datetime.fromisoformat(start or ago(hours=3))
    out = []
    for said, answer in pairs:
        stamp = at.isoformat(timespec="seconds")
        out += [{"at": stamp, "role": "user", "text": said}, {"at": stamp, "role": "assistant", "text": answer}]
        at += timedelta(minutes=1)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        use_temp_facts(self, self.dir)
        from mind import conclusions, forgetting, notebook, profiles
        from senses import people
        self.c, self.nb, self.fg, self.profiles = conclusions, notebook, forgetting, profiles
        self.people = {"Shannon": {"name": "Shannon", "facts": []}}
        for target, name, value in (
                (notebook, "DB_FILE", os.path.join(self.dir, "nb.db")),
                (people, "everyone", lambda: dict(self.people)),
                (people, "is_owner", lambda n: str(n).lower() == "ryan"),
                (profiles, "_owner_name", lambda: "Ryan"),
                (forgetting, "_names", lambda: {"ryan", "luna", "shannon"}),
                (conclusions, "enabled", lambda: True),
                (conclusions, "_due", {"key": None, "answer": False})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch("mind.embedmem.vectors", lambda texts: None)     # by words: no embedding server
        p.start()
        self.addCleanup(p.stop)

    def run_pass(self, entries, reply, **kw):
        self.prompts = []

        def ask(prompt):
            self.prompts.append(prompt)
            return reply(prompt) if callable(reply) else reply
        return self.c.write(ask, entries, **kw)


class Whose(Base):
    def test_each_exchange_goes_to_the_one_who_said_it(self):
        entries = turns(("I hate workarounds", "Noted."),
                        ("[Shannon] I paint on weekends", "Lovely!"),
                        ("[someone new] who are you", "I'm Luna."),
                        ("[Dave] hi", "Hi Dave."),                      # met only that session
                        ("[Ryan] typed at the desk", "Hey."),           # the owner by name is the owner
                        ("(A task you set yourself: \"check mail\")", "Done."),
                        ("*touches you on the head*", "Mm."))
        found = self.c.exchanges(entries)
        self.assertEqual({p: [x[1] for x in xs] for p, xs in found.items()},
                         {self.c.OWNER: ["I hate workarounds", "typed at the desk"],
                          "Shannon": ["I paint on weekends"]})
        self.assertEqual(found["Shannon"][0][2], "Lovely!")

    def test_a_user_line_with_no_answer_is_skipped(self):
        entries = turns(("first", "one"))
        entries.insert(0, {"at": ago(hours=4), "role": "user", "text": "lost"})
        self.assertEqual([x[1] for x in self.c.exchanges(entries)[self.c.OWNER]], ["first"])


class Pass(Base):
    def chat(self, n=8, **kw):
        return turns(*[(f"thing {i} about the build", f"answer {i}") for i in range(n)], **kw)

    def test_said_and_inferred_with_their_exchanges(self):
        entries = self.chat()
        reply = ("SAID: Ryan builds Luna on his own machines. (#2)\n"
                 "INFERRED: Ryan wants the root cause of a bug, not a workaround. (#1, #3)\n"
                 "INFERRED: Ryan dislikes being asked which option to pick. (#4)\n"   # one exchange: not enough
                 "**SAID:** Ryan streams on Thursdays (1 and 5)")
        done = self.run_pass(entries, reply)
        self.assertEqual((done["read"], done["failed"]), (8, False))
        got = {r["text"]: (r["kind"], r["sources"]) for r in self.c.rows(self.c.OWNER)}
        at = [e["at"] for e in entries if e["role"] == "user"]
        self.assertEqual(got, {
            "Ryan builds Luna on his own machines.": ("said", [at[1]]),
            "Ryan wants the root cause of a bug, not a workaround.": ("inferred", [at[0], at[2]]),
            "Ryan streams on Thursdays": ("said", [at[0], at[4]])})
        self.assertIn("#8 (", self.prompts[0])
        self.assertIn("Ryan: thing 0 about the build", self.prompts[0])

    def test_read_once(self):
        entries = self.chat()
        self.run_pass(entries, "NONE")
        self.assertFalse(self.c.due(entries))
        self.assertEqual(self.run_pass(entries, "NONE")["read"], 0)
        more = entries + self.chat(6, start=ago(minutes=30))
        self.assertTrue(self.c.due(more))
        self.assertEqual(self.run_pass(more, "NONE")["read"], 6)

    def test_a_few_wait_until_they_have_gone_quiet(self):
        self.assertFalse(self.c.due(self.chat(3)))
        self.assertTrue(self.c.due(self.chat(3, start=ago(days=2))))
        self.assertFalse(self.c.due(self.chat(10, start=ago(days=40))))     # older than the backlog

    def test_batches_and_a_limit_per_pass(self):
        entries = self.chat(45)
        done = self.run_pass(entries, "NONE", limit=2)
        self.assertEqual((done["read"], len(self.prompts)), (2 * self.c.BATCH, 2))
        self.assertEqual(self.run_pass(entries, "NONE")["read"], 0)    # the last 5: too few, and still recent
        self.assertEqual(self.run_pass(entries + self.chat(1, start=ago(minutes=5)), "NONE")["read"], 6)

    def test_you_first_then_whoever_has_most(self):
        entries = turns(*[(f"[Shannon] line {i}", "ok") for i in range(7)]) + self.chat(6, start=ago(hours=1))
        self.run_pass(entries, "NONE")
        self.assertIn("conversations with Ryan", self.prompts[0])
        self.assertIn("conversations with Shannon", self.prompts[1])
        self.assertIn("Shannon: line 0", self.prompts[1])

    def test_a_failed_call_reads_nothing(self):
        def boom(prompt):
            raise OSError("server down")
        entries = self.chat()
        self.assertTrue(self.run_pass(entries, boom)["failed"])
        self.assertTrue(self.c.due(entries))

    def test_nothing_she_has_already_or_a_fact_says(self):
        from mind import factstore
        factstore.add("Ryan streams on Thursdays")
        self.run_pass(self.chat(), "INFERRED: Ryan cares about the root cause of bugs. (#1, #2)")
        self.run_pass(self.chat(8, start=ago(hours=1)),
                      "INFERRED: Ryan cares about the root cause of bugs! (#1, #2)\n"
                      "SAID: Ryan streams on Thursdays. (#3)")
        self.assertEqual([r["text"] for r in self.c.rows()], ["Ryan cares about the root cause of bugs."])

    def test_outdated_and_wrong_ones_are_set_aside_and_shown(self):
        self.run_pass(self.chat(), "SAID: Ryan runs Luna on LM Studio. (#1)\n"
                                   "INFERRED: Ryan prefers long detailed answers. (#2, #3)")
        lm, long_ = [r["id"] for r in reversed(self.c.rows())]
        self.assertTrue(self.c.mark_wrong(long_))
        self.assertFalse(self.c.mark_wrong(long_))
        self.run_pass(self.chat(8, start=ago(hours=1)), "OUTDATED: C1 (#4)\n"
                      "INFERRED: Ryan prefers long detailed answers. (#5, #6)")   # set aside: not again
        self.assertIn("C1. (said) Ryan runs Luna on LM Studio.", self.prompts[0])
        self.assertIn("- Ryan prefers long detailed answers.", self.prompts[0].split("Set aside as wrong")[1])
        self.assertEqual(self.c.rows(), [])
        why = {r["id"]: r["why"] for r in self.c.rows(retired=True)}
        self.assertTrue(why[lm].startswith("outdated by what was said "))
        self.assertEqual(why[long_], "marked wrong")
        self.assertTrue(self.c.restore(long_))
        self.assertFalse(self.c.restore(long_))

    def test_an_outdated_one_can_come_true_again_but_a_wrong_one_cant(self):
        self.run_pass(self.chat(), "SAID: Ryan runs Luna on LM Studio. (#1)")
        old = self.c.rows()[0]["id"]
        self.run_pass(self.chat(8, start=ago(hours=2)), "OUTDATED: C1 (#2)")
        self.run_pass(self.chat(8, start=ago(hours=1)), "SAID: Ryan runs Luna on LM Studio. (#3)")
        self.assertEqual([r["text"] for r in self.c.rows()], ["Ryan runs Luna on LM Studio."])
        self.assertNotIn("LM Studio", self.prompts[0].split("Set aside as wrong")[1])
        self.assertTrue(self.c.mark_wrong(old, "on the memory page"))       # the outdated one, now wrong
        self.assertEqual(self.c.get(old)["why"], "marked wrong on the memory page")
        self.assertIn("LM Studio", self.c._prompt(self.c.OWNER, self.c.exchanges(self.chat(1))[self.c.OWNER], [],
                                                     self.c._wrong(self.c.OWNER)))

    def test_two_exchanges_in_one_second_across_a_batch_edge(self):
        entries = turns(*[(f"line {i}", "ok") for i in range(self.c.BATCH + 1)])
        entries[-2]["at"] = entries[-1]["at"] = entries[-4]["at"] = entries[-3]["at"]   # #20 and #21: one second
        self.run_pass(entries, "NONE", limit=1)
        self.assertEqual(self.c._marks()[self.c.OWNER][1], 1)
        later = entries + self.chat(5, start=ago(minutes=5))
        self.assertEqual([x[1] for x in self.c.unread(self.c.exchanges(later)[self.c.OWNER],
                                                      self.c._marks()[self.c.OWNER])][0], f"line {self.c.BATCH}")
        self.assertEqual(self.run_pass(later, "NONE")["read"], 6)

    def test_someone_forgotten_while_she_reads_keeps_nothing(self):
        entries = turns(*[(f"[Shannon] line {i}", "ok") for i in range(8)])

        def forget_meanwhile(prompt):
            self.people.pop("Shannon")
            return "SAID: Shannon paints on weekends. (#1)"
        self.run_pass(entries, forget_meanwhile)
        self.assertEqual((self.c.rows(), self.c._marks()), ([], {}))

    def test_the_exchanges_behind_one(self):
        entries = self.chat()
        self.run_pass(entries, "INFERRED: Ryan likes building things himself. (#2, #4)")
        cid = self.c.rows()[0]["id"]
        self.assertEqual([x[1] for x in self.c.sources_text(cid, entries)],
                         ["thing 1 about the build", "thing 3 about the build"])
        from commands import memory
        with mock.patch("mind.reflect._transcript", lambda: entries):
            said = memory._conclusions(f"why {cid}")
        self.assertIn("thing 3 about the build", said)
        self.assertIn("Ryan likes building things himself.", memory._conclusions("me"))
        self.assertIn("Set aside", memory._conclusions(f"wrong {cid}"))
        self.assertIn("No conclusions yet", memory._conclusions(""))
        self.assertIn(f"#{cid} Ryan likes building", memory._conclusions("ryan"))   # only set aside ones: still found
        self.assertIn("No conclusions about shannon", memory._conclusions("shannon"))


class Forgetting(Base):
    def test_a_forgotten_fact_takes_the_conclusions_carrying_it(self):
        self.run_pass(turns(*[(f"x{i}", "y") for i in range(8)]),
                      "SAID: Ryan works at the bakery downtown. (#1)\nSAID: Ryan streams on Thursdays. (#2)")
        self.assertEqual(self.fg._conclusions([self.fg.marks("Ryan works at the bakery")]), 1)
        self.assertEqual([r["text"] for r in self.c.rows()], ["Ryan streams on Thursdays."])

    def test_forgetting_a_person_takes_theirs(self):
        self.run_pass(turns(*[(f"[Shannon] line {i}", "ok") for i in range(8)]),
                      "SAID: Shannon paints on weekends. (#1)")
        self.assertTrue(self.c.rows("Shannon"))
        self.assertEqual(self.c.forget_person("Shannon"), 1)
        self.assertEqual((self.c.rows("Shannon"), self.c._marks()), ([], {}))


class IntoTheProfile(Base):
    def test_her_read_rides_beside_the_facts_and_a_new_one_rewrites_it(self):
        from mind import factstore
        for f in ("Ryan has a Radeon card", "Ryan streams on Thursdays", "Ryan lives in Canada"):
            factstore.add(f)
        asked = []
        ask = lambda prompt: asked.append(prompt) or "Ryan is a builder who streams and wants straight answers."
        self.assertEqual(self.profiles.write(ask), ["Ryan"])
        self.assertNotIn("concluded", asked[0])
        self.run_pass(turns(*[(f"x{i}", "y") for i in range(8)]),
                      "INFERRED: Ryan wants straight answers without fuss. (#1, #2)")
        self.assertEqual(self.profiles.write(ask), ["Ryan"])        # her conclusions changed under it
        self.assertIn("- (your read) Ryan wants straight answers without fuss.", asked[1])
        self.assertIn("never against a fact", asked[1])
        self.assertEqual(self.profiles.write(ask), [])


class TranscriptCache(unittest.TestCase):
    """mind/reflect.py reads the transcript once and then only what was added."""

    def test_a_rewritten_file_is_read_again_even_when_it_grew(self):
        from core import transcript
        from mind import reflect
        path = os.path.join(tempfile.mkdtemp(), "t.jsonl")
        line = lambda text: json.dumps({"at": "2026-11-25T01:00:00", "role": "user", "text": text}) + "\n"
        with open(path, "w") as f:
            f.write(line("I work at the bakery") + line("hi"))
        with mock.patch.object(transcript, "TRANSCRIPT_FILE", path), \
                mock.patch.dict(reflect._tcache, {"key": None, "size": 0, "entries": [], "file": None}):
            self.assertEqual(len(reflect._transcript()), 2)
            with open(path + ".new", "w") as f:          # a forget's rewrite, then more said
                f.write(line("hi") + line("a much longer line than the forgotten one was"))
            os.replace(path + ".new", path)
            self.assertEqual([e["text"] for e in reflect._transcript()],
                             ["hi", "a much longer line than the forgotten one was"])


if __name__ == "__main__":
    unittest.main()


class CheckIn(Base):
    """Once a day at most, one of her guesses about whoever she's talking to rides in the
    note on a turn for her to ask about; the next reading pass reads the answer."""

    def setUp(self):
        super().setUp()
        from core import history
        from llm import session
        from mind import mood
        from mind.mood import heavy, walkaway
        self.tail = []
        for target, name, value in ((session, "roleplay", lambda: False), (mood, "lewd", lambda: False),
                                    (heavy, "level", lambda: 0), (walkaway, "away", lambda: False),
                                    (history, "tail", lambda n=2: list(self.tail))):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def guess(self, text, days=3, kind="inferred", person=None, backed=""):
        person = person or self.c.OWNER
        return self.c._run(lambda c: c.execute(
            "INSERT INTO conclusions (person, text, kind, sources, created, backed) VALUES (?,?,?,?,?,?)",
            (person, text, kind, "[]", ago(days=days), backed)).lastrowid)

    def line(self, query="hey, how's it going", **turn):
        from core import turnctx

        turn = {"source": "typed", **turn}
        with turnctx.begin(**turn):
            first = self.c.check_line(True, query)
            self.assertEqual(self.c.check_line(True, query), first)        # the same turn, built again
            return first

    def forget_the_day(self):
        self.nb.put(self.c._ASKED, {})

    def test_the_oldest_unchecked_guess_once_a_day_in_their_own_words(self):
        old = self.guess("Ryan wants the root cause, not a workaround.", days=20)
        newer = self.guess("Ryan prefers short answers late at night.", days=5)
        with mock.patch("config.USER", "Ryan"), mock.patch("config.USER_THEM", "him"):
            got = self.line()
        self.assertEqual(got, '\nSomething you\'ve worked out about Ryan but never checked with him: '
                              '"Ryan wants the root cause, not a workaround." If it fits the conversation, ask him '
                              "about it in your own way. If it doesn't fit right now, leave it.\n")
        self.assertTrue(self.c.get(old)["asked"])
        self.assertEqual(self.line(), "")                                   # once a day
        self.forget_the_day()
        self.assertIn("short answers late at night", self.line())          # the next day: the next one
        self.forget_the_day()
        self.assertEqual(self.line(), "")                                   # both offered this week
        self.assertTrue(self.c.get(newer)["asked"])

    def week_on(self):
        self.forget_the_day()
        self.c._run(lambda c: c.execute("UPDATE conclusions SET asked=?", (ago(days=self.c.OFFER_GAP_DAYS + 1),)))

    def test_one_she_left_comes_round_again_a_week_later_three_times_at_most(self):
        cid = self.guess("Ryan wants the root cause, not a workaround.")
        self.assertIn("root cause", self.line())
        self.forget_the_day()
        self.c._run(lambda c: c.execute("UPDATE conclusions SET asked=?", (ago(days=self.c.OFFER_GAP_DAYS - 1),)))
        self.assertEqual(self.line(), "")                                   # not yet a week
        self.week_on()
        self.assertIn("root cause", self.line())
        self.week_on()
        self.assertIn("root cause", self.line())
        self.assertEqual(self.c.get(cid)["offers"], self.c.OFFER_TIMES)
        self.week_on()
        self.assertEqual(self.line(), "")                                   # left to fade as before
        self.assertEqual(self.c.get(cid)["kind"], "inferred")

    def test_whoever_the_user_is(self):
        self.guess("Shannon likes the portrait more than the tools.")
        # the name the agent file gives, as profiles reads it (the test setup pins it to Ryan)
        with mock.patch.object(self.profiles, "_owner_name", lambda: "Shannon"), mock.patch("config.USER_THEM", "her"):
            self.assertIn("about Shannon but never checked with her:", self.line())
        self.assertEqual(self.profiles.label.__module__, "mind.profiles")

    def test_a_guest_she_knows_gets_their_own(self):
        self.guess("Ryan wants the root cause, not a workaround.")
        self.guess("Shannon likes the portrait more than the tools.", person="Shannon")
        got = self.line(speaker="Shannon")
        self.assertIn("about Shannon but never checked with them:", got)
        self.assertNotIn("root cause", got)
        self.assertEqual(self.line(speaker="Stranger Dan"), "")             # nobody she knows

    def test_only_an_unchecked_guess_old_enough(self):
        self.guess("Ryan builds Luna on his own machines.", kind="said")
        self.guess("Ryan likes the dark theme.", days=0)                    # too new: the pass may still change it
        self.guess("Ryan wants the root cause, not a workaround.", backed=ago(days=1))
        self.assertEqual(self.line(), "")

    def test_held_back(self):
        from llm import session
        from mind import mood

        self.guess("Ryan wants the root cause, not a workaround.")
        self.assertEqual(self.line(source="job:backup", private=False, job="backup"), "")
        self.assertEqual(self.line(source="discord", remote="discord"), "")
        self.assertEqual(self.line(source="greeting"), "")
        self.assertEqual(self.line("*pulls the blanket over us* hey"), "")  # a scene
        self.tail = [{"role": "user", "content": "*curls up next to you*"}, {"role": "assistant", "content": "mew"}]
        self.assertEqual(self.line(), "")                                   # still in it
        self.tail = [{"role": "user", "content": "fix my script"},
                     {"role": "assistant", "content": "done", "tools": [{"name": "edit_file"}]}]
        self.assertEqual(self.line(), "")                                   # in the middle of work
        self.tail = []
        with mock.patch.object(session, "roleplay", lambda: True):
            self.assertEqual(self.line(), "")
        with mock.patch.object(mood, "lewd", lambda: True):
            self.assertEqual(self.line(), "")
        with mock.patch.object(self.c, "enabled", lambda: False):
            self.assertEqual(self.line(), "")
        from core import turnctx

        with turnctx.begin(source="typed"):
            self.assertEqual(self.c.check_line(False, "hi"), "")           # not private
        self.assertFalse(self.c.rows()[0]["asked"])                         # never handed over: still to ask
        self.assertIn("root cause", self.line("that's *really* annoying"))   # stress, not a scene

    def test_a_failure_is_no_line(self):
        with mock.patch.object(self.c, "_check_line", side_effect=RuntimeError("boom")):
            self.assertEqual(self.c.check_line(True, "hi"), "")


class CheckInAnswer(Base):
    """The reading pass after she asked: so, not so, or no answer."""

    def asked_guess(self, text="Ryan prefers staying in bed to working."):
        cid = self.c._run(lambda c: c.execute(
            "INSERT INTO conclusions (person, text, kind, sources, created, asked) VALUES (?,?,?,?,?,?)",
            (self.c.OWNER, text, "inferred", "[]", ago(days=5), ago(minutes=30))).lastrowid)
        return cid

    def chat(self, start):
        return turns(*[(f"thing {i}", f"answer {i}") for i in range(8)], start=start)

    def test_confirmed_becomes_something_they_said(self):
        cid = self.asked_guess()
        self.run_pass(self.chat(ago(minutes=34)), "CONFIRMED: C1 (#5)")
        self.assertIn("[you could ask Ryan about this one here]", self.prompts[0])
        self.assertIn("CONFIRMED: C<number>", self.prompts[0])
        got = self.c.get(cid)
        self.assertEqual((got["kind"], got["retired"]), ("said", ""))
        self.assertTrue(got["backed"])

    def test_not_so_is_set_aside_like_one_marked_wrong(self):
        cid = self.asked_guess()
        self.run_pass(self.chat(ago(minutes=34)), "NOT SO: C1 (#5)")
        got = self.c.get(cid)
        self.assertTrue(got["retired"])
        self.assertTrue(got["why"].startswith(self.c.WRONG))
        self.assertEqual([r["id"] for r in self.c._wrong(self.c.OWNER)], [cid])   # never concluded again

    def test_no_answer_leaves_it_and_only_an_asked_one_takes_one(self):
        cid = self.asked_guess()
        other = self.c._run(lambda c: c.execute(
            "INSERT INTO conclusions (person, text, kind, sources, created) VALUES (?,?,?,?,?)",
            (self.c.OWNER, "Ryan likes the dark theme everywhere.", "inferred", "[]", ago(days=5))).lastrowid)
        self.run_pass(self.chat(ago(minutes=34)), "NOT SO: C1 (#5)")        # C1 is the newer one: not asked
        self.assertEqual(self.c.get(other)["retired"], "")
        self.assertEqual(self.c.get(cid)["kind"], "inferred")

    def test_an_answer_read_in_the_next_pass_still_counts(self):
        cid = self.asked_guess()
        self.run_pass(self.chat(ago(minutes=5)), "CONFIRMED: C1 (#2)")     # these came after the one she asked in
        self.assertEqual(self.c.get(cid)["kind"], "said")

    def test_conversations_from_before_she_asked_dont_count(self):
        self.asked_guess()
        self.run_pass(self.chat(ago(hours=5)), "CONFIRMED: C1 (#5)")
        self.assertNotIn("you could ask", self.prompts[0])
        self.assertNotIn("CONFIRMED: C<number>", self.prompts[0])
        self.assertEqual(self.c.rows()[0]["kind"], "inferred")
