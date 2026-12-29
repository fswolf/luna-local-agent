"""An avatar that isn't a she in a bra: a he in a shirt, trousers and boxers, set up the way
anyone would (agent.json "pronouns", the model's own outfits.json), from the page's report on.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

import config  # noqa: E402
import tools  # noqa: E402
from core import turnctx  # noqa: E402
from life import clothes, clothes_words  # noqa: E402
from tools import wardrobe  # noqa: E402
from web import cards, livefeed  # noqa: E402

PIECES = ["shirt", "bottoms", "shoes", "loincloth"]


class He(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for p in (mock.patch.dict(clothes._state), mock.patch.dict(clothes._wanted), mock.patch.dict(clothes._going, look={}),
                  mock.patch.dict(clothes_words._turn, chosen=False, put_on=set(), acts=set()),
                  mock.patch.object(clothes, "_tame", lambda: False), mock.patch.object(clothes, "_file", lambda: os.path.join(self.dir, "outfit.json")),
                  mock.patch("config.PORTRAIT_CLOTHES", "both", create=True), mock.patch("config.PORTRAIT_MODEL", "models/sora/sora.vrm"),
                  mock.patch("config.AGENT_PRONOUNS", ("he", "him", "his")),
                  mock.patch.object(livefeed, "portrait_open", lambda: True),
                  mock.patch.object(livefeed, "emit", lambda kind, **d: self.sent.append(d))):
            p.start()
            self.addCleanup(p.stop)
        self.report()

    def report(self, wearing="dressed", off=()):
        clothes._going["look"] = {}
        self.assertTrue(clothes.report({"wearing": wearing, "off": list(off), "pieces": PIECES, "under": ["loincloth"], "set": "", "sets": [],
                                        "outfit": "clothes", "outfits": ["clothes"], "outfit_pieces": {"clothes": ["shirt", "bottoms", "shoes"]},
                                        "model": "models/sora/sora.vrm"}))
        self.sent.clear()

    def test_its_underwear_is_the_models(self):
        self.assertTrue(clothes._under("loincloth"))
        self.report("underwear", ["shirt", "bottoms", "shoes"])
        self.assertEqual(clothes._summary(PIECES, ["shirt", "bottoms", "shoes"]), "underwear")
        self.assertEqual(clothes._summary(PIECES, PIECES), "bare")
        self.assertIn("just your underwear", clothes.describe())
        clothes._state.update(under=[])                      # a restart
        clothes.restore()
        self.assertTrue(clothes._under("loincloth"))

    def test_the_tool_talks_about_what_it_wears(self):
        with turnctx.begin(source="typed"):
            spec = next(s for s in tools.specs(only={"change_outfit"}) if s["function"]["name"] == "change_outfit")
        text = json.dumps(spec)
        self.assertIn("a piece ('loincloth'), several ('loincloth, shirt, bottoms')", text)
        self.assertIn("'everything but loincloth'", text)
        self.assertNotRegex(text, r"\bbra\b|panties|nightgown")
        clothes._state.update(pieces=["top", "bra", "panties"])
        plain = tools._REGISTRY["change_outfit"]["spec"]
        self.assertEqual(wardrobe._own_examples(plain)["function"]["parameters"], plain["function"]["parameters"])
        self.assertNotIn("You have:", json.dumps(plain))                  # only in the copy that's sent

    def test_the_tool_changes_it(self):
        with turnctx.begin(source="typed"):
            said = wardrobe._change_outfit(take_off="everything but loincloth")
        self.assertIn("Done.", said)
        self.assertEqual(sorted(self.sent[-1]["off"]), ["bottoms", "shirt", "shoes"])
        self.assertNotRegex(said, r"(?i)\b(she|her)\b")

    def test_an_action_in_the_reply(self):
        with turnctx.begin(source="typed"):
            clothes_words.from_reply("*pulls his shirt over his head* There.")
        self.assertEqual(self.sent[-1]["off"], ["shirt"])
        self.report()
        clothes_words.new_turn()
        with turnctx.begin(source="typed"):
            clothes_words.from_reply("*pulls her shirt over her head*")      # someone else's
        self.assertEqual(self.sent, [])

    def test_a_card_carries_it(self):
        m = cards._outfits_map({"pieces": {"Cloth": "loincloth"}, "underwear": ["loincloth", "Bad!"]})
        self.assertEqual(m["underwear"], ["loincloth"])
        self.assertNotIn("underwear", cards._outfits_map({"pieces": {"Cloth": "top"}}))


class Prompts(unittest.TestCase):
    def test_the_model_is_never_told_its_a_she(self):
        """No tool's description or examples call the agent she or her."""
        for name, entry in tools._REGISTRY.items():
            self.assertNotRegex(re.sub(r"'[^']*'|\"[^\"]*\"", "", json.dumps(entry["spec"]["function"]["description"])),
                                r"(?i)\b(she|hers|herself)\b|\bher (?:own|portrait|3D|model|body)\b", name)

    def test_the_user_isnt_always_a_he(self):
        from life import dozing, reading

        with mock.patch.dict(reading._state, on=True, since=0.0, read=None), mock.patch.dict(dozing._state, on=True, since=0.0), mock.patch.object(config, "USER", "Shannon"):
            for line in (reading.describe(now=5), dozing.describe(now=5)):
                self.assertNotRegex(line, r"\b(He|he|his)\b")
        with mock.patch.dict(reading._state, on=False, ended=0.0, back=True, read=None), mock.patch.object(config, "USER", "Shannon"):
            self.assertIn("when Shannon came back", reading.describe(now=5))


if __name__ == "__main__":
    unittest.main()
