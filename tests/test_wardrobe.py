"""change_outfit (tools/wardrobe.py): asked to put on the blue set, she
said yes and nothing changed, since there was no tool to call."""
import unittest
from unittest import mock


class ChangeOutfit(unittest.TestCase):
    def setUp(self):
        from life import clothes
        import tools.wardrobe as w
        self.clothes, self.w = clothes, w
        self.state = {"wearing": "dressed", "off": [], "pieces": ["top", "skirt", "bra", "panties"],
                      "set": "white", "sets": ["white", "blue", "mint"]}
        self.worn, self.dressed = [], []
        for name, fn in (("known", lambda: dict(self.state)),
                         ("wear_set", lambda n, put_on=False: self.worn.append((n, put_on))),
                         ("dress_up", lambda: self.dressed.append(True)),
                         ("_tame", lambda: False)):
            p = mock.patch.object(clothes, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def test_puts_on_a_set_by_name(self):
        said = self.w._change_outfit("the blue set")
        self.assertEqual(self.worn, [("blue", True)])
        self.assertIn("blue set", said)
        self.assertIn("doesn't show", said)       # dressed: it's under her clothes

    def test_shows_when_undressed(self):
        self.state["wearing"] = "underwear"
        self.assertIn("it shows", self.w._change_outfit("Mint"))

    def test_no_such_set(self):
        said = self.w._change_outfit("red")
        self.assertEqual(self.worn, [])
        self.assertIn("white, blue, mint", said)
        self.assertIn("call change_outfit again", said)     # the close one, picked by her
        self.assertIn("until it says Done", said)

    def test_whole_words_only(self):
        self.state["sets"] = ["white", "red", "night-sky"]
        self.assertIn("nothing called 'covered'", self.w._change_outfit("covered"))
        self.w._change_outfit("the night sky one")
        self.assertEqual(self.worn, [("night-sky", True)])

    def test_longest_name_wins(self):
        self.state["sets"] = ["white", "blue", "light-blue"]
        self.w._change_outfit("the light blue set")
        self.assertEqual(self.worn, [("light-blue", True)])

    def test_list(self):
        said = self.w._change_outfit("list")
        self.assertIn("Nothing has changed yet", said)        # and she's told to call again with the name
        self.assertIn("call change_outfit again", said)
        self.assertIn("white, blue, mint", said)
        self.assertIn("white set on", said)
        self.assertEqual(self.worn, [])

    def test_partly_undressed_is_honest(self):
        self.state.update(wearing="partly", off=["top"])
        self.assertIn("depends on", self.w._change_outfit("blue"))

    def test_clothes_that_dont_come_off(self):
        self.state["wearing"] = "none"
        self.assertIn("don't come off", self.w._change_outfit("dressed"))
        self.assertEqual(self.dressed, [])

    def test_already_on(self):
        self.assertIn("Done: you have the white set on", self.w._change_outfit("white"))
        self.assertEqual(self.worn, [])                       # nothing sent again

    def test_the_set_shes_in_with_some_of_it_off(self):
        # asked to take her bra off, a call with the set's name mustn't put it back on
        self.state.update(wearing="partly", off=["bra"])
        said = self.w._change_outfit("white")
        self.assertIn("Nothing changed", said)
        self.assertIn("your bra is off", said)
        self.assertEqual(self.worn, [])
        self.state.update(off=["bra", "panties"])
        self.assertIn("bra and panties are off", self.w._change_outfit("white"))
        self.w._change_outfit("blue")                         # another set: that still goes on
        self.assertEqual(self.worn, [("blue", True)])

    def test_get_dressed(self):
        self.state["wearing"] = "underwear"
        self.assertIn("back on", self.w._change_outfit("dressed"))
        self.assertEqual(self.dressed, [True])
        self.state["wearing"] = "dressed"
        self.assertIn("already dressed", self.w._change_outfit("dressed"))

    def test_tame_mode_leaves_underwear_alone(self):
        with mock.patch.object(self.clothes, "_tame", lambda: True):
            self.assertIn("tame mode", self.w._change_outfit("blue"))
            self.assertEqual(self.worn, [])
            self.state["wearing"] = "underwear"
            self.assertIn("back on", self.w._change_outfit("dressed"))   # dressing is always fine

    def test_outfits(self):
        self.state.update(outfit="clothes", outfits=["clothes", "nightgown"], not_tame=["nightgown"])
        worn = []
        with mock.patch.object(self.clothes, "wear_outfit", worn.append, create=True):
            self.assertIn("changing into your nightgown", self.w._change_outfit("your nightgown"))
            self.assertIn("nightgown", self.w._change_outfit("list"))
            self.assertIn("nightgown for a nightie", self.w._change_outfit("nightie"))   # she picks the close one
            self.state["outfit"] = "nightgown"
            self.assertIn("Done: your nightgown is on", self.w._change_outfit("nightgown"))
            # asked to take it off: the page took it off, and she called this with "nightgown".
            # It put it straight back on (2026-12-25); now nothing changes
            self.state.update(wearing="underwear", off=["nightgown"])
            said = self.w._change_outfit("nightgown")
            self.assertIn("Nothing changed", said)
            self.assertIn("your nightgown is off", said)
            self.assertEqual(self.dressed, [])
            self.state.update(wearing="dressed", off=[])
            self.assertIn("back in your everyday clothes", self.w._change_outfit("dressed"))
            self.state["outfit"] = "clothes"
            with mock.patch.object(self.clothes, "_tame", lambda: True):
                self.assertIn("tame mode", self.w._change_outfit("nightgown"))
        self.assertEqual(worn, ["nightgown", "clothes"])
        self.state.update(sets=[], set="", pieces=[])
        self.assertTrue(self.w._has_clothes())             # outfits alone are something to change

    def test_no_sets(self):
        self.state.update(sets=[], set="")
        self.assertIn("no outfits or underwear sets", self.w._change_outfit("blue"))

    def test_offered_only_with_clothes(self):
        self.assertTrue(self.w._has_clothes())
        self.state.update(sets=[], pieces=[])
        self.assertFalse(self.w._has_clothes())

    def test_registered_grouped_and_not_for_stream_chat(self):
        import config
        import tools
        self.assertIn("change_outfit", tools._REGISTRY)
        self.assertEqual(tools.group_of("change_outfit"), "Wardrobe")
        self.assertNotIn("change_outfit", config.CHAT_TOOLS)
        # through the registry, the way a turn calls it, not the function directly
        tools._REGISTRY["change_outfit"]["run"](wear="blue")
        self.assertEqual(self.worn, [("blue", True)])


if __name__ == "__main__":
    unittest.main()
