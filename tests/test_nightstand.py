"""Her nightstand (life/nightstand.py): what's on portrait/nightstand.json (a copy of it here),
taken and put back by her own choice, in a conversation (tools/nightstand.py) or her free time
(mind/freetime.py), and by nothing else. The notebook is a temporary one, the portrait events
are caught.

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
from tests import stand_file  # noqa: E402

import config  # noqa: E402
import tools  # noqa: E402
from core import turnctx  # noqa: E402
from life import away, coffee, dozing, nightstand, plushie, reading  # noqa: E402
from mind import freetime, notebook, reflect, situation  # noqa: E402
from tools import nightstand as stand  # noqa: E402
from web import livefeed  # noqa: E402

PROP = {"book_open": "book", "plush": "mochi", "mug": "cup", "blanket": "blanket", "pacifier": "binky", "glowstick_pink": "glowsticks"}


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
                  mock.patch.object(nightstand, "_own", set()), mock.patch.dict(dozing._state, on=False),
                  mock.patch.object(config, "PORTRAIT_MODEL", "models/sora/sora.vrm"),
                  ):
            p.start()
            self.addCleanup(p.stop)
        stand_file.use_copy(self)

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
        nightstand._out.clear()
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
        with stand_file.switched("cup"):
            self.assertEqual(nightstand.have(), ["book", "mochi", "glowsticks", "blanket", "binky"])
        with mock.patch.object(config, "PORTRAIT_MODEL", "models/sigewinne/x.model3.json"):
            self.assertEqual(nightstand.have(), [])

    def test_switched_off_while_she_has_it(self):
        """She keeps things for days now: without this, one switched off stayed out until a restart."""
        for item, mod in (("mochi", plushie), ("cup", coffee), ("book", reading)):
            nightstand.take(item)
            mod.tick()
            self.assertTrue(nightstand.is_out(item))
            with stand_file.switched(item):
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

        for args in (("list",), ("",), ("lava lamp",), ("", "lamp")):
            said = stand._use_nightstand(*args)
            self.assertTrue(said.startswith("Nothing has changed."), said)
            self.assertIn("On your nightstand: your book (The Moonlit Library, next: chapter one), Mochi (your moon-cat plushie)", said)
            self.assertTrue(claims._DID_NOTHING.match(said))
        self.assertIn("nothing called 'lava lamp'", stand._use_nightstand("lava lamp"))
        self.assertEqual(self.said(), [])
        with stand_file.switched("book"):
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
                ([], "- Mochi (your moon-cat plushie)\n- your blanket", ["mochi", "blanket"]), ([], "Blanket\nMochi", ["mochi", "blanket"]),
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
        for name in ("the book", "the coffee cup", "the glow sticks", "the blanket", "the binky"):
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
            self.assertIn("On the nightstand: the book, Mochi, the coffee cup, the glow sticks, the blanket and the binky.", run("/nightstand"))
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


class Switches(Base):
    """"enabled" in the file: a thing switched off isn't on the nightstand, and isn't named."""

    def test_the_worn_ones_can_be_switched_off(self):
        self.assertIn("blanket", nightstand.have())
        with stand_file.switched("blanket"), stand_file.switched("binky"):
            self.assertEqual(nightstand.have(), ["book", "mochi", "cup", "glowsticks"])

    def test_switched_off_while_worn_goes_back_at_once(self):
        nightstand.take("binky")
        self.said()
        with stand_file.switched("binky"):
            nightstand.settle("binky")
        self.assertEqual(self.said(), [("binky", False)])
        self.assertFalse(nightstand.is_out("binky"))

    def test_or_on_the_next_look(self):
        nightstand.take("glowsticks")
        self.said()
        with stand_file.switched("glowsticks"):
            nightstand.tick()
        self.assertEqual(self.said(), [("glowsticks", False)])

    def test_one_you_handed_over_switched_off_stays(self):
        with stand_file.switched("blanket"):
            nightstand.take("blanket")
            nightstand.settle("blanket")
            nightstand.tick()
        self.assertTrue(nightstand.is_out("blanket"))

    def test_what_went_back_is_forgotten(self):
        nightstand.take("blanket")
        nightstand.take("book")
        self.assertEqual(nightstand._own, {"blanket", "book"})
        nightstand.put_back("blanket")
        reading.finish(look_up=False)                  # the book's own routine puts it down, and says so
        nightstand.changed()
        self.assertEqual(nightstand._own, set())

    def test_the_held_ones_are_left_to_their_own_tick(self):
        nightstand.take("cup")
        with stand_file.switched("cup"):
            nightstand.settle("cup")                 # life/coffee.py puts it back on its next tick
            self.assertTrue(nightstand.switched_off("cup"))

    def test_the_tool_names_only_whats_on(self):
        with stand_file.switched("glowsticks"), stand_file.switched("binky"):
            text = tools._spec(tools._REGISTRY["use_nightstand"])["function"]["description"]
            listing = stand.listing()
        self.assertEqual(text, "Take something from your nightstand to have with you in your portrait, or put it back: your book, "
                         "Mochi (your moon-cat plushie), your coffee cup or your blanket. They're yours to use whenever you feel "
                         "like it, for as long as you like. You only have one with you when you call this: writing that you hug "
                         "Mochi or put your book down changes nothing. Your hands hold one thing at a time (the book, Mochi or "
                         "the coffee cup); the blanket goes with anything.")
        params = json.dumps(tools._spec(tools._REGISTRY["use_nightstand"])["function"]["parameters"])
        for gone in ("binky", "glow", "pacifier"):
            self.assertNotIn(gone, text + listing + params)
        with stand_file.switched("book"), stand_file.switched("mochi"), stand_file.switched("blanket"):
            params = json.dumps(tools._spec(tools._REGISTRY["use_nightstand"])["function"]["parameters"]).lower()
        for gone in ("book", "mochi", "blanket"):
            self.assertNotIn(gone, params)
        self.assertIn("(the book, Mochi or the coffee cup); the blanket goes with anything.", listing)
        with stand_file.switched("mochi"), stand_file.switched("cup"), stand_file.switched("glowsticks"):
            self.assertEqual(stand._told(["book", "blanket"]).split("call this: ")[1],
                             "writing that you put your book down changes nothing. The blanket goes with anything.")
        self.assertIn("(the book, Mochi, the coffee cup or the glow sticks); the blanket and the binky go with anything.",
                      tools._spec(tools._REGISTRY["use_nightstand"])["function"]["description"])


class TheGlowSticks(Base):
    def test_one_in_each_hand(self):
        nightstand.take("mochi")
        nightstand.take("blanket")
        self.said()
        self.assertTrue(nightstand.take("glowsticks"))
        self.assertEqual(self.said(), [("mochi", False), ("glowsticks", True)])
        self.assertEqual(nightstand.out(), ["glowsticks", "blanket"])
        self.assertIn("From your nightstand: a glow stick in each hand and your blanket round your shoulders", situation._hands())
        self.assertEqual(nightstand.named("my glowsticks, and a glow stick"), ["glowsticks"])

    def test_dozing_off_puts_them_back(self):
        nightstand.take("glowsticks")
        self.said()
        nightstand.falling_asleep()
        self.assertEqual(self.said(), [("glowsticks", False)])

    def test_walking_off_puts_them_down_not_the_blanket(self):
        nightstand.take("glowsticks")
        nightstand.take("blanket")
        with mock.patch.object(nightstand, "_walked_away", lambda: True):
            nightstand.tick()
        self.assertEqual(nightstand.out(), ["blanket"])

    def test_the_rave_set_leaves_hers(self):
        from commands import portrait

        nightstand.take("glowsticks")
        with mock.patch("web.livefeed.emit") as emit, mock.patch("ui.add_message"), mock.patch.dict(portrait._rave, on=True):
            portrait.handle("/rave off")
        emit.assert_any_call("prop", name="glowstick_pink", on=True)


class ItsFile(Base):
    """portrait/nightstand.json: read as it changes, and a new entry is a new thing to take."""

    def test_a_new_thing(self):
        stand_file.change("fan", name="your paper fan", out="your paper fan in your hand", short="the fan", hands=True,
                          prop="fan", words=["paper fan", "fan"])
        self.assertIn("fan", nightstand.have())
        self.assertEqual(stand._use_nightstand("my fan"), "Done. You have with you: your paper fan in your hand.")
        self.assertEqual([d for k, d in self.events if k == "prop"][-1:], [{"name": "fan", "on": True}])
        self.assertIn("your paper fan", tools._spec(tools._REGISTRY["use_nightstand"])["function"]["description"])
        self.assertIn("the glow sticks or the fan)", stand.listing())
        self.assertEqual(stand._also(), "Also: your paper fan, paper fan, fan.")            # for matching (tools/routing.py)
        nightstand.take("book")
        self.assertEqual(nightstand.out(), ["book"])                                      # one thing in the hands

    def test_defaults_for_what_it_leaves_out(self):
        stand_file.change("hat", prop="hat")
        self.assertEqual({k: nightstand.items()["hat"][k] for k in ("enabled", "hands", "name", "out", "short", "words")},
                         {"enabled": True, "hands": False, "name": "your hat", "out": "your hat", "short": "the hat", "words": ("hat",)})

    def test_what_it_cant_use_is_left_out(self):
        stand_file.change("lamp", name="your lamp")                        # no prop: nothing to show
        stand_file.change("Big Lamp", prop="lamp")
        self.assertNotIn("lamp", nightstand.items())
        self.assertNotIn("Big Lamp", nightstand.items())
        self.assertIn("book", nightstand.items())

    def test_a_broken_file_keeps_what_it_said(self):
        self.assertIn("mochi", nightstand.have())
        with open(nightstand.FILE, "w") as f:
            f.write('{"book": {"enabled": true,')
        nightstand._file["stamp"] = None
        with mock.patch.object(nightstand.logbook, "warn") as warned:
            self.assertIn("mochi", nightstand.have())
        self.assertIn("can't be read", warned.call_args[0][1])

    def test_numbers(self):
        self.assertEqual(nightstand.number("cup", "minutes", 1), 40)
        stand_file.change("cup", minutes="lots")
        self.assertEqual(nightstand.number("cup", "minutes", 40), 40)

    def test_keeps_asleep(self):
        stand_file.change("fan", hands=True, prop="fan")
        with mock.patch.object(dozing, "_later", lambda *a: None):
            for item, asleep in (("mochi", True), ("fan", False)):
                dozing._state["on"] = True
                nightstand.take(item)
                self.assertEqual(dozing.asleep(), asleep, item)

    def test_saving_a_switch_changes_only_its_line(self):
        before = open(nightstand.FILE).read().splitlines()
        self.assertEqual(config.save_any("nightstand.binky.enabled", "off"), (False, True))
        self.assertEqual(config.save_any("nightstand.cup.minutes", "25"), (25, True))
        after = open(nightstand.FILE).read().splitlines()
        self.assertEqual([i for i, (a, b) in enumerate(zip(before, after)) if a != b],
                         [before.index(next(x for x in before if x.startswith('  "cup"'))),
                          before.index(next(x for x in before if x.startswith('  "binky"')))])
        self.assertNotIn("binky", nightstand.have())
        self.assertEqual(nightstand.number("cup", "minutes", 40), 25)
        for path, raw in (("nightstand.binky.enabled", "maybe"), ("nightstand.cup.minutes", "-3"), ("nightstand.cup.minutes", "nan"),
                          ("nightstand.lamp.enabled", "on"), ("nightstand.cup.words", "x"), ("nightstand.cup", "1"),
                          ("nightstand.binky.minutes", "5")):
            with self.assertRaises(ValueError, msg=(path, raw)):
                config.save_any(path, raw)

    def test_words_are_words_whatever_is_in_them(self):
        with mock.patch.object(nightstand.logbook, "warn") as warned:
            stand_file.change("fan", prop="fan", words=["c++ fan", "(fan)", "!!!", "éventail", "ぬいぐるみ", "", "  Paper   FAN ",
                                                        "o'clock fan", "moon-fan", 7])
            self.assertEqual(nightstand.items()["fan"]["words"], ("éventail", "ぬいぐるみ", "paper fan", "o'clock fan", "moon-fan", "7"))
        self.assertEqual(sorted(str(c[0][4]) for c in warned.call_args_list), ["!!!", "(fan)", "c++ fan"])
        for said, want in {"un éventail": ["fan"], "ぬいぐるみ": ["fan"], "ぬいぐるみをください": ["fan"], "a paper fan": ["fan"],
                           "the Moon-Fan": ["fan"], "my moon fan": ["fan"], "an o'clock fan": ["fan"],
                           "my c++ fan": [], "a c fan": [], "the (fan)": [], "fanatic": []}.items():
            self.assertEqual(nightstand.named(said), want, said)
        stand_file.change("fan", words=["++"])
        self.assertEqual(nightstand.items()["fan"]["words"], ("fan",))                      # none left: its name

    def test_enabled_is_true_or_false(self):
        with mock.patch.object(nightstand.logbook, "warn") as warned:
            for value, on in (("no", False), (0, False), ("off", False), ("false", False), (False, False),
                              ("yes", True), (1, True), ("maybe", True), (None, True)):
                stand_file.change("blanket", enabled=value)
                self.assertEqual(nightstand.enabled("blanket"), on, value)
        self.assertEqual(len(warned.call_args_list), 2)                                    # "maybe" and null

    def test_the_routines_are_always_held(self):
        stand_file.change("cup", hands=False)
        self.assertTrue(nightstand.held("cup"))
        nightstand.take("book")
        nightstand.take("cup")
        self.assertEqual(nightstand.out(), ["cup"])

    def test_a_number_below_nothing_is_the_default(self):
        stand_file.change("cup", wake=-1)
        self.assertEqual(nightstand.number("cup", "wake", 0.03), 0.03)

    def test_reset(self):
        config.save_any("nightstand.blanket.enabled", "off")
        config.save_any("nightstand.cup.minutes", "25")
        self.assertTrue(config.reset_setting("nightstand.blanket.enabled"))
        self.assertTrue(config.reset_setting("nightstand.binky.enabled"))                # on in the test's copy: shipped off
        self.assertTrue(config.reset_setting("nightstand.cup.minutes"))
        self.assertFalse(config.reset_setting("nightstand.cup.minutes"))                 # at it already
        self.assertEqual([nightstand.setting(f"nightstand.{p}") for p in ("blanket.enabled", "binky.enabled", "cup.minutes")],
                         [True, False, 40])
        stand_file.change("fan", prop="fan", enabled=False)
        self.assertTrue(config.reset_setting("nightstand.fan.enabled"))                 # not shipped: on
        self.assertEqual(config.current("nightstand.cup.minutes"), 40)
        self.assertEqual(config.file_of("nightstand.cup.minutes"), "portrait/nightstand.json")

    def test_set_by_hand(self):
        from commands import settings

        stand_file.change("fan", prop="fan")
        with mock.patch("ui.add_message") as said:
            self.assertTrue(settings.handle("/set nightstand.fan.enabled off"))
            self.assertIn("nightstand.fan.enabled", said.call_args[0][1])
            settings.handle("/set nightstand.fan.enabled")
            self.assertIn("nightstand.fan.enabled = ", said.call_args[0][1])
        self.assertFalse(nightstand.enabled("fan"))

    def test_the_file_is_written_whatever_is_left_in_it(self):
        import json
        from core import config_file

        path = os.path.join(self.dir, "w.json")
        for data in ({}, {"_about": "x"}, {"_about": "x", "book": {}}, {"book": {}}, {"book": {}, "_about": "x"}):
            config_file.write_stand(data, path)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), data)

    def test_watched_from_main_only(self):
        with mock.patch.object(nightstand.threading, "Thread") as thread:
            nightstand.restore()
        thread.assert_not_called()
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py"), encoding="utf-8") as f:
            self.assertIn("nightstand.start()", f.read())

    def test_a_save_says_what_is_wrong_with_the_file(self):
        nightstand.items()                                                  # read while it was fine (what stands)
        with open(nightstand.FILE, "w") as f:
            f.write('{"book": {"enabled": true,')
        for save in (lambda: config.save_any("nightstand.cup.minutes", "5"), lambda: config.reset_setting("nightstand.binky.enabled")):
            with self.assertRaises(ValueError) as said:
                save()
            self.assertIn("nightstand.json can't be read (line 1, column ", str(said.exception))
            self.assertIn("fix it by hand, then save again", str(said.exception))
        with open(nightstand.FILE, "w") as f:
            f.write("[1, 2]")
        with self.assertRaisesRegex(ValueError, r"nightstand\.json can't be read \(it isn't a \{\.\.\.\} of things\)"):
            config.save_any("nightstand.cup.minutes", "5")
        os.remove(nightstand.FILE)
        with mock.patch.object(nightstand, "EXAMPLE", os.path.join(self.dir, "none.json")):
            with self.assertRaisesRegex(ValueError, "isn't there, and neither is portrait/nightstand.example.json"):
                config.save_any("nightstand.cup.minutes", "5")
        from commands import settings

        with open(nightstand.FILE, "w") as f:
            f.write("{oops")
        with mock.patch("ui.add_message") as shown:
            settings.handle("/set nightstand.cup.minutes 5")
        self.assertIn("Couldn't set that: ", shown.call_args[0][1])
        self.assertIn("can't be read (line 1, column 2", shown.call_args[0][1])
        from web import settings_web

        ok, said, _ = settings_web.reset("nightstand.binky.enabled")
        self.assertFalse(ok)
        self.assertTrue(said.startswith(os.path.relpath(nightstand.FILE, config.BASE_DIR) + " can't be read"), said)

    def test_the_shipped_one_until_yours_is_made(self):
        os.remove(nightstand.FILE)
        nightstand._file["stamp"] = "gone"
        self.assertIn("blanket", nightstand.have())                        # read from the example
        self.assertNotIn("binky", nightstand.have())                       # shipped switched off
        config.save_any("nightstand.blanket.enabled", "off")
        self.assertTrue(os.path.exists(nightstand.FILE))                   # yours, made by the save
        self.assertNotIn("blanket", nightstand.have())
        with open(stand_file.SHIPPED, encoding="utf-8") as f:
            self.assertIn('"blanket": {"enabled": true', f.read())            # the shipped one untouched

    def test_the_shipped_file(self):
        with open(stand_file.SHIPPED, encoding="utf-8") as f:
            text = f.read()
        import json

        data = json.loads(text)
        self.assertEqual(list(data), ["_about", "book", "mochi", "cup", "glowsticks", "blanket", "binky"])
        self.assertEqual({k: v["enabled"] for k, v in data.items() if k != "_about"},
                         {"book": True, "mochi": True, "cup": True, "glowsticks": False, "blanket": True, "binky": False})
        from core import config_file

        path = os.path.join(self.dir, "again.json")
        config_file.write_stand(data, path)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), text)                                  # as shipped: a save moves nothing else
        self.assertNotIn("\u2014", text)


if __name__ == "__main__":
    unittest.main()
