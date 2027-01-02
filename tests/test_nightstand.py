"""Her nightstand (life/nightstand.py): the book, Mochi, the cup, the blanket and the binky,
taken and put back by her own choice, in a conversation (tools/nightstand.py) or her free time
(mind/freetime.py), and by nothing else. The notebook is a temporary one, the portrait events
are caught.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
import tools  # noqa: E402
from core import turnctx  # noqa: E402
from life import away, coffee, dozing, nightstand, plushie, reading  # noqa: E402
from mind import freetime, notebook, reflect, situation  # noqa: E402
from tools import nightstand as stand  # noqa: E402
from web import livefeed  # noqa: E402

PROP = {"book_open": "book", "plush": "mochi", "mug": "cup", "blanket": "blanket", "pacifier": "binky"}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.events = []
        for mod in (coffee, plushie, reading):
            mod._state.update(on=False, since=0.0, ended=None) if "ended" in mod._state else mod._state.update(on=False, since=0.0, sips=0)
            self.addCleanup(mod._state.update, on=False)
        for p in (mock.patch.object(notebook, "DB_FILE", os.path.join(self.dir, "nb.db")),
                  mock.patch.object(livefeed, "emit", lambda kind, **d: self.events.append((kind, d))),
                  mock.patch.object(livefeed, "portrait_open", lambda: True),
                  mock.patch.dict(nightstand._worn, blanket=False, binky=False),
                  mock.patch.object(nightstand, "_own", set()), mock.patch.dict(dozing._state, on=False),
                  mock.patch.object(config, "PORTRAIT_MODEL", "models/sora/sora.vrm"),
                  mock.patch.object(config, "PORTRAIT_READING", True), mock.patch.object(config, "PORTRAIT_COFFEE", True),
                  mock.patch.object(config, "PORTRAIT_PLUSHIE", True)):
            p.start()
            self.addCleanup(p.stop)

    def said(self):
        """[(item, out or back)] the portrait was told, in order."""
        got = [(PROP[d["name"]], d["on"]) for k, d in self.events if k == "prop"]
        self.events.clear()
        return got


class Things(Base):
    def test_one_thing_in_her_hands_and_worn_ones_with_anything(self):
        for item in ("blanket", "mochi", "binky", "cup"):
            self.assertTrue(nightstand.take(item))
        self.assertEqual(self.said(), [("blanket", True), ("mochi", True), ("binky", True), ("mochi", False), ("cup", True)])
        self.assertEqual(nightstand.out(), ["cup", "blanket", "binky"])
        self.assertFalse(nightstand.take("cup"))
        self.assertTrue(nightstand.put_back("cup"))
        self.assertFalse(nightstand.put_back("cup"))

    def test_the_book_goes_down_for_mochi_without_a_look_up(self):
        nightstand.take("book")
        nightstand.take("mochi")
        self.assertNotIn("gesture", [k for k, _ in self.events])
        self.assertEqual(self.said(), [("book", True), ("book", False), ("mochi", True)])

    def test_exactly_these(self):
        nightstand.take("book")
        nightstand.take("blanket")
        self.assertEqual(nightstand.have_out(["blanket", "mochi", "cup"]), (["mochi"], ["book"]))      # two for her hands: the first
        self.assertEqual(nightstand.out(), ["mochi", "blanket"])
        self.assertEqual(nightstand.have_out([]), ([], ["mochi", "blanket"]))

    def test_an_empty_cup_is_a_fresh_one(self):
        nightstand.take("cup")
        self.assertIn("empty", (coffee._state.update(since=-10 ** 6), nightstand.on_now())[1])
        self.assertEqual(nightstand.have_out(["cup"]), (["cup"], []))
        self.assertNotIn("empty", nightstand.on_now())
        self.assertEqual(self.said(), [("cup", True)])

    def test_kept_over_a_restart_but_the_book(self):
        nightstand.take("blanket")
        nightstand.take("mochi")
        nightstand.take("book")
        self.assertEqual(notebook.get("nightstand"), ["book", "blanket"])
        nightstand.take("mochi")
        for mod in (coffee, plushie, reading):
            mod._state.update(on=False)
        nightstand._worn.update(blanket=False, binky=False)
        self.said()
        nightstand.restore()
        self.assertEqual(nightstand.out(), ["mochi", "blanket"])
        notebook.put("nightstand", ["book"])
        reading._state.update(on=False)
        nightstand.restore()
        self.assertFalse(reading.holding())
        for junk in ("mochi", {"a": 1}, ["lamp", 3], None):          # hand-edited or from another version
            notebook.put("nightstand", junk)
            nightstand.restore()

    def test_what_the_routines_put_down_themselves_is_kept_too(self):
        nightstand.take("mochi")
        with mock.patch.object(plushie, "_walked_away", lambda: True):
            plushie.tick()
        self.assertEqual(notebook.get("nightstand"), [])

    def test_switched_off_isnt_on_it(self):
        with mock.patch.object(config, "PORTRAIT_COFFEE", False):
            self.assertEqual(nightstand.have(), ["book", "mochi", "blanket", "binky"])
        with mock.patch.object(config, "PORTRAIT_MODEL", "models/sigewinne/x.model3.json"):
            self.assertEqual(nightstand.have(), [])

    def test_switched_off_while_she_has_it(self):
        """She keeps things for days now: without this, one switched off stayed out until a restart."""
        for item, mod, setting in (("mochi", plushie, "PORTRAIT_PLUSHIE"), ("cup", coffee, "PORTRAIT_COFFEE"), ("book", reading, "PORTRAIT_READING")):
            nightstand.take(item)
            mod.tick()
            self.assertTrue(nightstand.is_out(item))
            with mock.patch.object(config, setting, False):
                mod.tick()
                self.assertFalse(nightstand.is_out(item), item)
                self.assertEqual(notebook.get("nightstand"), [])
                nightstand.take(item)                                    # yours to hand her all the same (/coffee)
                mod.tick()
                self.assertTrue(nightstand.is_out(item), item)
            nightstand.put_back(item)

    def test_handed_a_book_asleep_she_wakes(self):
        with mock.patch.object(dozing, "_later", lambda *a: None):
            for item, asleep in (("mochi", True), ("blanket", True), ("book", False)):
                dozing._state["on"] = True
                nightstand.take(item)
                self.assertEqual(dozing.asleep(), asleep, item)

    def test_named(self):
        for said, want in {"my teddy bear": ["mochi"], "the moon-cat": ["mochi"], "Mochi, and my blankie": ["mochi", "blanket"],
                           "pacifier": ["binky"], "a mug of coffee": ["cup"], "bookshelf": [], "my book": ["book"], "": [],
                           "the blanket and the book": ["blanket", "book"], "soother": ["binky"]}.items():
            self.assertEqual(nightstand.named(said), want, said)

    def test_what_she_knows_each_turn(self):
        for item in ("mochi", "blanket", "binky"):
            nightstand.take(item)
        line = situation._hands()
        self.assertIn("In your arms: Mochi", line)
        self.assertIn("your blanket round your shoulders and your binky in your mouth", line)
        nightstand.have_out([])
        self.assertNotIn("nightstand", situation._hands())


class TheTool(Base):
    def test_taking_and_putting_back(self):
        self.assertEqual(stand._use_nightstand("mochi"), "Done. You have with you: Mochi in your arms.")
        said = stand._use_nightstand(take="coffee, blanket")
        self.assertIn("Done. You have with you: your coffee cup in your hands and your blanket round your shoulders.", said)
        self.assertIn("Mochi went back: your hands hold one thing at a time.", said)
        self.assertIn("already like that", stand._use_nightstand("blanket"))
        self.assertEqual(stand._use_nightstand(put_back="everything"), "Done. It's all on your nightstand, nothing's out.")
        self.assertEqual(stand._use_nightstand(take="mochi", put_back="everything"), "Done. You have with you: Mochi in your arms.")

    def test_all_but_one(self):
        nightstand.have_out(["mochi", "blanket", "binky"])
        stand._use_nightstand(put_back="everything but Mochi")
        self.assertEqual(nightstand.out(), ["mochi"])

    def test_two_for_her_hands(self):
        said = stand._use_nightstand("mochi, book")
        self.assertEqual(nightstand.out(), ["mochi"])
        self.assertIn("You couldn't take the book as well", said)

    def test_the_book_says_when_it_goes_down(self):
        self.assertIn("put the book down when someone talks to you next", stand._use_nightstand("book"))

    def test_a_look_or_something_it_hasnt_got_changes_nothing(self):
        from llm import claims

        for args in (("list",), ("",), ("glow sticks",), ("", "lamp")):
            said = stand._use_nightstand(*args)
            self.assertTrue(said.startswith("Nothing has changed."), said)
            self.assertIn("On your nightstand: your book (The Moonlit Library, next: chapter one), Mochi, your moon-cat plushie", said)
            self.assertTrue(claims._DID_NOTHING.match(said))
        self.assertIn("nothing called 'glow sticks'", stand._use_nightstand("glow sticks"))
        self.assertEqual(self.said(), [])
        with mock.patch.object(config, "PORTRAIT_READING", False):
            self.assertIn("The book isn't on your nightstand.", stand._use_nightstand("book"))
            self.assertEqual(nightstand.out(), [])

    def test_offered(self):
        self.assertEqual(tools.group_of("use_nightstand"), "Nightstand")
        self.assertNotIn("use_nightstand", config.CHAT_TOOLS)               # never stream chat's
        with turnctx.begin(source="typed"):
            self.assertIn("use_nightstand", [s["function"]["name"] for s in tools.specs(only=tools.roleplay_names())])
        self.assertTrue(stand._there())
        with mock.patch.object(config, "PORTRAIT_MODEL", "models/x.face.json"):
            self.assertFalse(stand._there())
        with mock.patch.object(livefeed, "portrait_open", lambda: False), \
                mock.patch("life.clothes.known", return_value={"wearing": ""}):
            self.assertFalse(stand._there())                             # never had a portrait open
            nightstand.take("mochi")
            self.assertTrue(stand._there())                              # but what's out can go back

    def test_decided_on_and_not_called_is_sent_back(self):
        """The same follow-up her clothes get (llm/second_look.py), and not for the furniture."""
        from mind import thoughtlog

        self.assertTrue(thoughtlog.decided("He asked about Mochi. I should use use_nightstand to take him.", "use_nightstand"))
        self.assertFalse(thoughtlog.decided("I should say I will use the nightstand for my book.", "use_nightstand"))


class HerOwnWords(Base):
    def test_what_she_says_is_what_she_has(self):
        for had, said, want in (
                ([], "Mochi", ["mochi"]), ([], "Mochi and my blanket.", ["mochi", "blanket"]), ([], "coffee - because it's cold", ["cup"]),
                (["mochi"], "nothing", []), (["mochi"], "Nothing.", []), (["mochi"], "put everything back", []),
                (["mochi", "blanket"], "just the blanket", ["blanket"]), (["book", "blanket"], "put the book back", ["blanket"]),
                (["book"], "put the book down and take Mochi", ["mochi"]), (["mochi"], "the same", ["mochi"]),
                (["mochi", "blanket"], "keep Mochi", ["mochi", "blanket"]), (["mochi"], "keep Mochi, and my binky", ["mochi", "binky"]),
                (["cup"], "stay as I am", ["cup"]), (["mochi"], "my blanket, without Mochi", ["blanket"]),
                ([], "**Mochi**, \"blanket\"", ["mochi", "blanket"]), ([], "mochi, book, binky", ["mochi", "binky"]),
                ([], "- Mochi, your moon-cat plushie\n- your blanket", ["mochi", "blanket"]), ([], "Blanket\nMochi", ["mochi", "blanket"]),
                (["mochi"], "Mochi\n\nIt's quiet, no need for a book.", ["mochi"]), ([], "nothing but the blanket", ["blanket"]),
                (["mochi", "blanket"], "nothing except Mochi", ["mochi"]), (["mochi"], "everything except the book", ["mochi", "blanket", "binky"]),
                (["mochi"], "leave everything as it is", ["mochi"]), (["mochi", "blanket"], "put everything back except the blanket", ["blanket"]),
                (["mochi"], "nothing right now", []), (["mochi"], "I don't want anything", []), (["blanket"], "take off the blanket", []),
                (["mochi", "blanket"], "let go of Mochi", ["blanket"]), (["blanket"], "Mochi instead of the blanket", ["mochi"]),
                (["mochi", "blanket"], "swap Mochi for my book", ["book", "blanket"]), (["book", "blanket"], "put the book back and take Mochi", ["mochi", "blanket"]),
                (["mochi"], "the blanket too", ["mochi", "blanket"]), (["mochi"], "Mochi, because the blanket is too warm", ["mochi"])):
            nightstand.have_out([])
            nightstand.have_out(had)
            got = stand.pick(said)
            self.assertIsNotNone(got, said)
            self.assertEqual(sorted(nightstand.out()), sorted(want), (had, said))
        for said in ("hmm, something cosy", "", None, "the moon"):
            self.assertIsNone(stand.pick(said), said)

    def test_the_list_has_no_order_to_copy(self):
        firsts = {stand.listing().splitlines()[0] for _ in range(60)}
        self.assertGreater(len(firsts), 3)
        self.assertIn("It's all on your nightstand", stand.listing())


class FreeTime(Base):
    def setUp(self):
        super().setUp()
        self.replies, self.asked = [], []
        away.clear()
        self.addCleanup(away.clear)

        def ask(model, prompt, think=0, max_tokens=700, temperature=0.3):
            self.asked.append(prompt)
            return self.replies.pop(0)

        for p in (mock.patch.object(reflect, "_yield", lambda: None), mock.patch.object(reflect, "_ask", ask),
                  mock.patch.object(freetime, "_mood", lambda: "calm"), mock.patch("config.USER_NAME", "Ryan"),
                  mock.patch("config.SELF_FREE_TIME_CHOICES", "journal, nightstand, rest")):
            p.start()
            self.addCleanup(p.stop)

    def go(self, *replies):
        shown = []
        self.replies = list(replies)
        return freetime.spend("m", show=shown.append), [x.split(" (/freetime")[0] for x in shown]

    def test_she_picks(self):
        entry, shown = self.go("nightstand - I want something to hug", "Mochi, blanket")
        self.assertEqual((entry["what"], entry["title"]), ("nightstand", "Mochi and the blanket"))
        self.assertEqual(nightstand.out(), ["mochi", "blanket"])
        self.assertEqual(shown, [f"{config.AGENT_NAME} took Mochi and the blanket from the nightstand in free time"])
        self.assertIn('you said this to Ryan: "I want something to hug"', self.asked[1])
        self.assertIn("in your free time you took Mochi and the blanket", away.since(0)[-1]["text"])

    def test_it_knows_what_it_has_before_picking(self):
        nightstand.take("mochi")
        line = next(x for x in freetime._choice_prompt(freetime.menu()).splitlines() if x.startswith("- nightstand"))
        self.assertIn("(you have Mochi in your arms; on it: ", line)
        for name in ("the book", "the coffee cup", "the blanket", "the binky"):
            self.assertIn(name, line)

    def test_kept_is_said_once(self):
        nightstand.take("mochi")
        self.assertEqual(self.go("nightstand - comfy", "Mochi")[1], [f"{config.AGENT_NAME} kept Mochi out in free time"])
        self.assertEqual(self.go("nightstand - comfy", "same")[1], [])
        self.assertEqual(self.go("nightstand - tea time", "coffee")[1], [f"{config.AGENT_NAME} took the coffee cup from the nightstand and put Mochi back in free time"])

    def test_an_answer_that_means_nothing_is_a_rest(self):
        entry, shown = self.go("nightstand - hm", "something soft")
        self.assertEqual((entry["what"], shown, nightstand.out()), ("rest", [], []))

    def test_only_with_a_portrait_to_show_it(self):
        self.assertIn("nightstand", freetime.menu())
        with mock.patch.object(config, "PORTRAIT_MODEL", "models/x.face.json"):
            self.assertNotIn("nightstand", freetime.menu())

    def test_not_in_her_sleep(self):
        with mock.patch.dict(dozing._state, on=True):
            self.assertNotIn("nightstand", freetime.menu())

    def test_said_by_its_name(self):
        for reply in ("Mochi - I need a cuddle", "I think I'll go to my nightstand", "Night stand: a blanket"):
            self.assertEqual(freetime._parse(reply, ["journal", "nightstand", "rest"])[0], "nightstand", reply)
        for reply in ("my_blanket", "I'd like to curl up with Mochi for a bit"):
            self.assertEqual(freetime._parse(reply, ["journal", "nightstand", "rest"])[0], "nightstand", reply)
        self.assertEqual(freetime._parse("I'd like to read with Mochi in my lap", ["read", "nightstand"])[0], "read")


class Commands(Base):
    def test_by_hand(self):
        from commands import life

        with mock.patch("ui.add_message") as said:
            def run(text):
                self.assertTrue(life.handle(text))
                return said.call_args[0][1]
            self.assertIn("On the nightstand: the book, Mochi, the coffee cup, the blanket and the binky.", run("/nightstand"))
            self.assertEqual(run("/nightstand mochi blanket"), "Taken out: Mochi and the blanket.")
            self.assertEqual(run("/nightstand mochi"), "That's out already.")
            self.assertEqual(run("/nightstand mochi book"), "That's out already.")             # one thing in the hands: the first
            self.assertIn("Out: Mochi and the blanket.", run("/nightstand"))
            self.assertEqual(run("/nightstand off mochi"), "Put back: Mochi.")
            self.assertEqual(run("/nightstand off"), "Put back: the blanket.")
            self.assertEqual(run("/nightstand off"), "It's all on the nightstand already.")
            self.assertIn("book is open at chapter one", run("/read"))
            self.assertIn("Coffee poured", run("/coffee"))
            self.assertEqual(nightstand.out(), ["cup"])
            self.assertIn("Mochi", run("/plushie"))
            self.assertIn("down", run("/plushie off"))
            self.said()
            from commands import portrait

            self.assertTrue(portrait.handle("/blanket off"))                 # the one from dozing off isn't on the nightstand's list
            self.assertEqual(self.said(), [("blanket", False)])
            with mock.patch.object(config, "PORTRAIT_MODEL", "x.face.json"):
                self.assertIn("can't hold anything", run("/nightstand"))


if __name__ == "__main__":
    unittest.main()


class Switches(Base):
    """portrait.nightstand.<item>.enabled: the blanket and the binky have theirs too."""

    def test_the_worn_ones_can_be_switched_off(self):
        self.assertIn("blanket", nightstand.have())
        with mock.patch.object(config, "PORTRAIT_BLANKET", False, create=True), \
                mock.patch.object(config, "PORTRAIT_BINKY", False, create=True):
            self.assertEqual(nightstand.have(), ["book", "mochi", "cup"])

    def test_switched_off_while_worn_goes_back_at_once(self):
        nightstand.take("binky")
        self.said()
        with mock.patch.object(config, "PORTRAIT_BINKY", False, create=True):
            nightstand.settle("binky")
        self.assertEqual(self.said(), [("binky", False)])
        self.assertFalse(nightstand.is_out("binky"))

    def test_one_you_handed_over_switched_off_stays(self):
        with mock.patch.object(config, "PORTRAIT_BLANKET", False, create=True):
            nightstand.take("blanket")
            nightstand.settle("blanket")
        self.assertTrue(nightstand.is_out("blanket"))

    def test_the_held_ones_are_left_to_their_own_tick(self):
        nightstand.take("cup")
        with mock.patch.object(config, "PORTRAIT_COFFEE", False):
            nightstand.settle("cup")                 # life/coffee.py puts it back on its next tick
            self.assertTrue(nightstand.switched_off("cup"))


class OldSettings(unittest.TestCase):
    """config/portrait.py: portrait.nightstand, over the old portrait.reading/plushie/coffee."""

    def stand(self, portrait, item, old=""):
        from config import portrait as cfg
        with mock.patch.object(cfg, "_portrait_cfg", portrait), \
                mock.patch.object(cfg, "_stand_cfg", dict(portrait.get("nightstand") or {})):
            return cfg._stand(item, old)

    def test_old_keys_still_read(self):
        self.assertEqual(self.stand({"coffee": {"enabled": False, "minutes": 20}}, "cup", "coffee"),
                         {"enabled": False, "minutes": 20})
        self.assertEqual(self.stand({"plushie": {"enabled": False}}, "mochi", "plushie"), {"enabled": False})

    def test_the_new_block_wins_key_by_key(self):
        self.assertEqual(self.stand({"coffee": {"enabled": False, "minutes": 20},
                                     "nightstand": {"cup": {"minutes": 55}}}, "cup", "coffee"),
                         {"enabled": False, "minutes": 55})

    def test_nothing_set_is_empty(self):
        self.assertEqual(self.stand({}, "blanket"), {})
        self.assertEqual(self.stand({"nightstand": {"binky": 3}, "reading": "x"}, "binky"), {})
        self.assertEqual(self.stand({"reading": "x"}, "book", "reading"), {})
