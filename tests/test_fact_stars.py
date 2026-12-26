"""Asterisks in a fact (mind/longterm.py _stars): "*giggles* Of course~" is a
piece of a reply and is turned away; "Ryan really *hates* Windows" is a fact
with a word stressed, kept without the stars. By every way in to the facts."""
import unittest
from unittest import mock

from tests.test_forgetting import Base


class Telling(Base):
    def kept(self, text):
        return self.lt.plain(text) if self.lt._looks_like_valid_fact(text) else None

    def test_stress_is_kept_without_its_stars(self):
        for said, fact in (("Ryan really *hates* Windows", "Ryan really hates Windows"),
                           ("Ryan's favourite book is *Dune*.", "Ryan's favourite book is Dune."),
                           ("Ryan's cat, *Mochi*, is grey", "Ryan's cat, Mochi, is grey"),
                           ("Ryan likes *Dune* and *Foundation*", "Ryan likes Dune and Foundation"),
                           ("Ryan's rule: *never* suggest Windows", "Ryan's rule: never suggest Windows"),
                           ("Ryan's rule is *always use Fedora*", "Ryan's rule is always use Fedora"),
                           ('Ryan likes "Dune" *and* Foundation', 'Ryan likes "Dune" and Foundation'),
                           ("Ryan's **big** and *small* cats", "Ryan's **big** and small cats")):
            self.assertEqual(self.kept(said), fact)
            self.assertEqual(self.lt.why_not(said), "")
            self.assertEqual(self.lt.plain(fact), fact)

    def test_an_action_is_a_piece_of_a_reply(self):
        for said in ("*giggles softly* Ryan likes tea", "Ryan likes tea. *purrs*", "Ryan likes tea~ *tail flicks*",
                     "Ryan likes tea \U0001F338 *tail flicks*", "Ryan likes tea *smiles warmly at him*", "*giggles * Of course",
                     "Ryan likes tea *I grin slightly* a lot", "Ryan likes tea - *tilts head slowly* - and rain",
                     '"I am fine." *A soft laugh escapes me.* "Tea"', "softly*giggles* sure", "*giggles* it's in /home/ryan",
                     "*I lean in close, my tail curling round your wrist as I look up at you, warm and slow and content* Ryan likes tea"):
            self.assertIsNone(self.kept(said), said)
            self.assertIn("part of your reply", self.lt.why_not(said))
            self.assertEqual(self.lt.plain(said), said)

    def test_a_star_that_means_something_stays(self):
        for said in ("Ryan cleans up with cp *foo* /mnt/nas", "Ryan runs `rm *old* now` nightly", "Ryan uses *nix and *BSD at home",
                     "run bash ~/x.sh --match *late* daily", "Ryan's cron is 0 4 * * * for backups",
                     "Ryan deletes *.log and *.tmp files", "*nix is what Ryan runs, never *Windows"):
            self.assertEqual(self.kept(said), said)

    def test_nothing_is_nothing(self):
        for said in ("", None, "NONE", "none.", "*NONE*"):
            self.assertIsNone(self.kept(said))
            self.assertEqual(self.lt.why_not(said), "it was empty")


class EveryWayIn(Base):
    def facts(self):
        return self.store.active_facts()

    def extract(self, reply, asked=False):
        lines = []
        with mock.patch.object(self.lt, "_ask_extractor", return_value=reply), \
                mock.patch.object(self.lt.logbook, "info", side_effect=lambda where, text, *a: lines.append(text % a)):
            self.lt._extract_fact_sqlite("m", "hi", "hello", asked)
        return lines

    def test_her_tool_saves_it_and_says_what_it_saved(self):
        from tools import memory

        with mock.patch.object(memory, "_reminder_offer", return_value="") as offer:
            self.assertEqual(memory._remember_fact("Ryan really *hates* Windows"), "Saved: Ryan really hates Windows")
            offer.assert_called_once_with("Ryan really hates Windows")
            self.assertIn("already know", memory._remember_fact("Ryan really hates *Windows*"))     # the same fact
            self.assertIn("part of your reply", memory._remember_fact("*purrs* Ryan likes tea"))
        self.assertEqual(self.facts(), ["Ryan really hates Windows"])

    def test_her_tool_changes_it_with_its_history(self):
        from tools import memory

        self.lt.add_fact("Ryan streams on Tuesdays")
        with mock.patch.object(memory, "_reminder_offer", return_value=""):
            said = memory._update_fact("streams on Tuesdays", "Ryan streams on *Thursdays*", since="2026-12")
            self.assertIn("Updated: 'Ryan streams on Thursdays'", said)
            self.assertIn("part of your reply", memory._update_fact("streams", "*nods* Ryan streams on Fridays"))
        self.assertEqual(self.facts(), ["Ryan streams on Thursdays"])
        self.assertEqual(self.store.details(self.facts())["Ryan streams on Thursdays"][0], "2026-12")
        self.lt.update_fact("streams on Thursdays", "Ryan streams on *Thursday* nights", mistake=True)
        self.assertEqual(self.facts(), ["Ryan streams on Thursday nights"])

    def test_the_background_pass(self):
        log = self.extract("NEW | books | Ryan's favourite book is *Dune*")
        self.assertIn("kept (not sure): \"Ryan's favourite book is Dune\"", log)
        self.extract("REPLACE | Ryan's favourite book is Dune | Ryan's favourite book is *Hyperion* | since 2026-12")
        self.assertEqual(self.facts(), ["Ryan's favourite book is Hyperion"])
        self.extract("Ryan *never* works Sundays", asked=True)
        self.assertEqual(sorted(self.facts()), ["Ryan never works Sundays", "Ryan's favourite book is Hyperion"])

    def test_what_it_drops_is_in_the_log(self):
        self.lt.add_fact("Ryan likes tea")
        for reply in ("NEW | drinks | *giggles* Ryan likes cocoa", "REPLACE | Ryan likes tea | *giggles* Ryan likes cocoa"):
            log = self.extract(reply)
            self.assertIn("not kept (it reads like part of your reply, not a fact): '*giggles* Ryan likes cocoa'", log)
        log = self.extract("REPLACE | something never said | Ryan likes tea")         # nothing to replace, and known
        self.assertTrue(any(line.startswith("not kept (known already") for line in log), log)
        for nothing in ("NONE", "None."):
            self.assertFalse(any("kept" in line for line in self.extract(nothing)))
        self.assertEqual(self.facts(), ["Ryan likes tea"])                            # and the old one wasn't retired

    def test_a_forgotten_one_stays_forgotten(self):
        self.lt.add_fact("Ryan works at the bakery")
        self.lt.forget_fact("bakery")
        self.assertFalse(self.lt.add_fact("Ryan works at the *bakery*"))
        self.assertIn("forget", self.lt.why_not("Ryan works at the *bakery*"))
        self.assertTrue(self.lt.add_fact("Ryan works at the *bakery*", again=True))
        self.assertEqual(self.facts(), ["Ryan works at the bakery"])

    def test_a_guests(self):
        from core import lmstudio
        from senses import people

        got, log = [], []
        with mock.patch.object(self.lt, "_guest", lambda: "Shannon"), mock.patch.object(self.lt, "get_facts", return_value=[]), \
                mock.patch.object(people, "add_fact", side_effect=lambda name, fact: got.append((name, fact)) or True), \
                mock.patch.object(lmstudio, "chore", side_effect=lambda p, **k: p), \
                mock.patch.object(self.lt.logbook, "info", side_effect=lambda where, text, *a: log.append(text % a)), \
                mock.patch.object(self.lt.requests, "post") as post:
            for said in ("Shannon *loves* cats", "*purrs* Shannon loves cats", "NONE."):
                post.return_value.json.return_value = {"choices": [{"message": {"content": said}}]}
                self.lt._extract_fact("m", "hi", "hello")
        self.assertEqual(got, [("Shannon", "Shannon loves cats")])
        self.assertEqual([line[:8] for line in log], ["kept: 'S", "not kept"])
        self.assertEqual(self.facts(), [])

    def test_the_nightly_merge(self):
        from mind import notebook, reflect

        self.lt.add_fact("Ryan likes the book Dune")
        self.lt.add_fact("Ryan's favourite book is Dune")
        rows = sorted(self.store.rows(), key=lambda r: r[0])
        with mock.patch.object(reflect, "_pairs", return_value=[(0.9, rows[0], rows[1])]), \
                mock.patch.object(reflect, "_ask", return_value="SAME: Ryan's favourite book is *Dune*"), \
                mock.patch.object(reflect, "_yield"), mock.patch.object(reflect, "_model", return_value="m"), \
                mock.patch.object(notebook, "get", side_effect=lambda k, d=None, **x: d), mock.patch.object(notebook, "put", create=True):
            reflect.tidy_facts("m")
        self.assertEqual(self.facts(), ["Ryan's favourite book is Dune"])


del Base

if __name__ == "__main__":
    unittest.main()
