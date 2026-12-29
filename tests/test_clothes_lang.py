"""The words for clothes (portrait/clothes.json, <model>.outfits.json): what the user says, what the
model is told and what comes off are the same thing. 2026-12-29, Sora in the dress, bra and panties off:
"take off your dress" was sent as the nightgown, and answered "It's already like that. You have on: top, socks." """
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
from commands import portrait as portrait_cmd  # noqa: E402
from core import turnctx  # noqa: E402
from life import clothes, clothes_lang, clothes_words, gestures  # noqa: E402
from tools import wardrobe  # noqa: E402
from web import cards, livefeed, portrait_config  # noqa: E402

SORA = {"pieces": ["top", "socks", "bra", "panties"], "outfits": ["clothes", "nightgown"], "not_tame": ["nightgown"],
        "outfit_pieces": {"clothes": ["top"], "nightgown": ["nightgown"]}, "under": ["bra", "panties"],
        "set": "lavender", "sets": ["white", "lavender", "cherry"], "model": "models/sora/sora.vrm"}
HIS = {"pieces": ["top", "bottoms", "socks", "boxers"], "outfits": ["clothes"], "outfit": "clothes",
       "outfit_pieces": {"clothes": ["top", "bottoms"]}, "under": ["boxers"], "set": "", "sets": []}


class Words(unittest.TestCase):
    mode = "model"

    def setUp(self):
        self.sent, self.dir = [], tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for p in (mock.patch.dict(clothes._state), mock.patch.dict(clothes._wanted), mock.patch.dict(clothes._going, look={}),
                  mock.patch.dict(clothes_words._turn, chosen=False, put_on=set(), acts=set()), mock.patch.dict(clothes_lang._read_files, clear=True),
                  mock.patch.object(clothes, "_tame", lambda: False), mock.patch.object(clothes, "_file", lambda: os.path.join(self.dir, "outfit.json")),
                  mock.patch("config.PORTRAIT_CLOTHES", self.mode, create=True), mock.patch("config.PORTRAIT_MODEL", "models/sora/sora.vrm"),
                  mock.patch("config.AGENT_PRONOUNS", None), mock.patch.object(livefeed, "portrait_open", lambda: True),
                  mock.patch.object(livefeed, "emit", lambda kind, **d: self.sent.append(d))):
            p.start()
            self.addCleanup(p.stop)

    def on(self, outfit="clothes", off=(), wearing=None, **other):
        clothes._going["look"] = {}
        pieces = SORA["outfit_pieces"][outfit] + ["socks", "bra", "panties"]
        self.assertTrue(clothes.report({**SORA, "pieces": pieces, "outfit": outfit, "off": list(off),
                                        "wearing": wearing or ("partly" if off else "dressed"), **other}))
        self.sent.clear()

    def his(self, off=(), called=None, pronouns="he/him"):
        """A male model of our own, by its file alone: the agent file says nothing."""
        clothes._going["look"] = {}
        file = {"pronouns": pronouns, "called": {"top": ["jacket", "blazer"]} if called is None else called}
        p = mock.patch.object(clothes_lang, "_model_file", lambda model=None: file)
        p.start()
        self.addCleanup(p.stop)
        self.assertTrue(clothes.report({**HIS, "wearing": "partly" if off else "dressed", "off": list(off)}))
        self.sent.clear()


class Dress(Words):
    def test_the_model_is_told_its_a_dress(self):
        self.on(off=("bra", "panties"))
        self.assertEqual(clothes.describe(), "Wearing: your dress, without your bra and panties")
        self.assertEqual(wardrobe.on_now(), "You have on: dress, socks.")
        with turnctx.begin(source="typed"):
            spec = next(s for s in tools.specs(only={"change_outfit"}) if s["function"]["name"] == "change_outfit")
        self.assertIn("You have: bra, dress, nightgown, panties, socks.", spec["function"]["description"])
        self.assertIn("dress", wardrobe._what_there_is())
        self.on("nightgown")
        self.assertIn("Wearing: your nightgown", clothes.describe())
        self.on(wearing="underwear", off=("top",))
        self.assertIn("your dress is off", clothes.describe())

    def test_the_turn_from_the_log(self):
        self.on(off=("bra", "panties"))
        with turnctx.begin(source="typed", said="luna dear please take off your dress"):
            said = wardrobe._change_outfit(take_off="nightgown")                    # what it sent
            self.assertEqual(said, "Nothing has changed: you're not wearing the nightgown. You have on: dress, socks. "
                                   "If they meant something you have on, call change_outfit again with its name now.")
            self.assertFalse(clothes_words._turn["chosen"])
            self.assertEqual(self.sent, [])
            for asked in ("dress", "the dress", "white dress", "sundress", "top"):
                self.on(off=("bra", "panties"))
                self.assertEqual(wardrobe._change_outfit(take_off=asked), "Done. You have on: socks.", asked)
                self.assertEqual(sorted(self.sent[-1]["off"]), ["bra", "panties", "top"], asked)

    def test_dress_is_whatever_is_on_over_the_underwear(self):
        self.on("nightgown")
        with turnctx.begin(source="typed"):
            self.assertIn("Done.", wardrobe._change_outfit(take_off="dress"))
            self.assertEqual((self.sent[-1]["outfit"], self.sent[-1]["off"]), ("nightgown", ["nightgown"]))
            self.on("nightgown")
            self.assertIn("You have on: dress, ", wardrobe._change_outfit(wear="dress"))
            self.assertEqual(self.sent[-1]["outfit"], "clothes")
            self.on()
            self.assertIn("You have on: nightgown", wardrobe._change_outfit(wear="nightie"))        # a word from the list
        self.on(off=("top",))
        with turnctx.begin(source="typed"):
            self.assertIn("It's already like that", wardrobe._change_outfit(take_off="dress"))      # off, and it is

    def test_free_time_reads_and_says_it(self):
        self.on()
        self.assertIn("- dress", wardrobe.wardrobe().splitlines())
        for said, wearing in (("dress, cherry", "dress, cherry"), ("nightie, cherry", "nightgown, cherry"), ("just the dress, nothing under it", "dress with nothing under it"),
                              ("clothes, lavender", "dress, lavender")):
            self.assertEqual(wardrobe.wearing(wardrobe.choose(said)), wearing, said)

    def test_half_undressed_says_whats_on(self):
        for outfit, name in (("clothes", "dress"), ("nightgown", "nightgown")):
            label = SORA["outfit_pieces"][outfit][0]
            self.on(outfit, off=(label, "bra"))
            self.assertEqual(clothes.describe(), f"Wearing: just your socks and panties, your {name} and bra are off")
            self.on(outfit, off=("bra",))
            self.assertEqual(clothes.describe(), f"Wearing: your {name}, without your bra")
        for off in ([], ["top"], ["bra"], ["top", "bra"], ["top", "panties"], ["socks"]):           # never on and off at once
            self.on(off=off, wearing="underwear" if off == ["top"] else None)
            said = clothes.describe()
            self.assertLessEqual(said.count("dress"), 1, said)
            self.assertLessEqual(len(re.findall(r"\bbra\b", said)), 1, said)

    def test_what_it_answers_in_free_time(self):
        self.on()
        for said, wearing in (("no dress", "just underwear, lavender"), ("my underwear, no dress", "just underwear, lavender"),
                              ("white dress and socks", "dress, lavender"), ("the dress over the cherry set", "dress, cherry"),
                              ("dress up in the cherry nightgown", "nightgown, cherry"), ("to dress in something cozy", None), ("a suit", None)):
            look = wardrobe.choose(said)
            self.assertEqual(look and wardrobe.wearing(look), wearing, said)

    def test_the_tags_say_dress_too(self):
        self.on()
        with mock.patch("config.PORTRAIT_CLOTHES", "tags"), mock.patch.object(clothes, "_in_the_mood", lambda: True):
            self.assertIn("dress_off", clothes.offered())
            for tag in ("dress_off", "top_off"):
                self.assertTrue(clothes.from_tag(tag))
                self.assertEqual(self.sent[-1]["off"], ["top"])

    def test_the_command(self):
        out = []
        self.on()
        with mock.patch.object(portrait_cmd.ui, "add_message", lambda who, text: out.append(text)):
            portrait_cmd.handle("/outfit off dress")
            self.assertEqual(self.sent[-1]["off"], ["top"])
            self.on("nightgown")
            portrait_cmd.handle("/outfit off dress")
            self.assertEqual(self.sent[-1]["off"], ["nightgown"])
            self.on()
            portrait_cmd.handle("/outfit off white dress")
            self.assertEqual(self.sent[-1]["off"], ["top"])
            self.on("nightgown")
            portrait_cmd.handle("/outfit wear dress")
            self.on(off=("top",))
            portrait_cmd.handle("/outfit")
        self.assertIn("dressed, without: dress", out[-1])
        self.assertIn("(pieces: dress, socks, bra, panties)", out[-1])
        self.assertIn("Outfit: dress (/outfit wear <name>: dress, nightgown)", out[-1])
        self.assertIn("Changing into: dress.", out[-2])


class Both(Words):
    mode = "both"

    def test_said_and_written(self):
        for who, said, off in (("you", "take off your dress", ["top"]), ("you", "slip out of that sundress", ["top"]),
                               ("agent", "slips out of my dress", ["top"]), ("agent", "takes off her dress", ["top"])):
            self.on()
            self.assertEqual(clothes_words.read(said, who, clothes.known()), ([], off), said)
        self.on()
        with turnctx.begin(source="typed"):
            clothes_words.from_user("take off your dress")
            self.assertEqual(self.sent[-1]["off"], ["top"])


class His(Words):
    mode = "both"

    def test_the_models_own_file_says_he(self):
        self.assertEqual(clothes_lang.pronouns(), ("she", "her", "her"))
        self.his()
        self.assertEqual(clothes_lang.pronouns(), ("he", "him", "his"))
        self.assertEqual(gestures._own("a hand on her chest"), "a hand on his chest")
        self.assertEqual(portrait_config.portrait_config()["pronouns"], ["he", "him", "his"])
        with mock.patch("config.AGENT_PRONOUNS", ("they", "them", "their")):          # the agent file's come first
            self.assertEqual(clothes_lang.pronouns(), ("they", "them", "their"))

    def test_his_words(self):
        self.his()
        got = clothes.known()
        for who, said, want in (("you", "take off your jacket", ["top"]), ("you", "take off your blazer", ["top"]),
                                ("you", "lose the trunks", ["boxers"]), ("you", "take off your boxer briefs", ["boxers"]),
                                ("you", "take off your slacks", ["bottoms"]), ("you", "take off your suit", ["dress"]),
                                ("agent", "takes off his jacket", ["top"]), ("agent", "kicks off his briefs", ["boxers"]), ("agent", "takes off her jacket", [])):
            self.assertEqual(clothes_words.read(said, who, got), ([], want), said)
        with turnctx.begin(source="typed"):
            self.assertEqual(wardrobe._change_outfit(take_off="blazer, underpants"), "Done. You have on: bottoms, socks.")
        self.his(off=("top",))
        self.assertEqual(clothes.off_said(clothes.known()), "your jacket")

    def test_a_name_that_is_another_pieces_label(self):
        """A model with a jacket over its top: the top can't be called jacket as well."""
        self.his(called={"top": ["jacket", "vest"], "bottoms": ["bottoms", "kilt"]})
        clothes._state.update(pieces=["top", "jacket", "bottoms", "boxers"], outfit_pieces={"clothes": ["top", "jacket", "bottoms"]})
        self.assertEqual([clothes_lang.called(p) for p in ("top", "jacket", "bottoms", "top 2")], ["vest", "jacket", "bottoms", "vest 2"])
        with turnctx.begin(source="typed"):
            self.assertEqual(wardrobe._change_outfit(take_off="jacket"), "Done. You have on: vest, bottoms, boxers.")

    def test_briefs_are_what_the_model_has(self):
        self.his(called={})
        self.assertEqual(clothes_lang.piece_for("briefs", ["panties", "boxers"])[0], "boxers")
        self.his(called={}, pronouns="she/her")
        self.assertEqual(clothes_lang.piece_for("briefs", ["panties", "boxers"])[0], "panties")
        self.assertEqual(clothes_lang.piece_for("briefs", ["boxers"])[0], "boxers")
        self.his(called={}, pronouns="xe/xem/xyr")                      # no list of its own: they/them's
        self.assertEqual(clothes_lang.piece_for("white tank top", ["top", "undershirt"]), ("undershirt", "white"))


class Files(Words):
    def test_an_edit_counts_at_once_and_a_broken_one_keeps_the_last(self):
        path = os.path.join(self.dir, "clothes.json")
        shutil.copy(clothes_lang._file(), path)
        with mock.patch.object(clothes_lang, "_file", lambda: path), mock.patch.object(clothes_lang.logbook, "warn") as warn:
            self.assertEqual(clothes_lang.piece_for("tunic", ["top"])[0], "")
            data = json.load(open(path, encoding="utf-8"))
            data["she/her"]["pieces"]["top"].append("tunic")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            self.assertEqual(clothes_lang.piece_for("tunic", ["top"])[0], "top")
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"she/her": {"pieces": {,')
            self.assertEqual([clothes_lang.piece_for("tunic", ["top"])[0] for _ in range(3)], ["top"] * 3)
            self.assertEqual(warn.call_count, 1)
            for odd in ("[]", '{"she/her": 5}', '{"she/her": {"pieces": [], "outfit": "dress", "underwear": null}}', '{"she/her": {"pieces": {"top": 7}}}'):
                clothes_lang._read_files.clear()
                with open(path, "w", encoding="utf-8") as f:
                    f.write(odd)
                self.on()
                self.assertIn("Done.", wardrobe._change_outfit(take_off="dress"), odd)
            os.remove(path)
            self.assertIn("dress", clothes_lang.words().outfit)

    def test_the_shipped_lists(self):
        data = json.load(open(clothes_lang._file(), encoding="utf-8"))
        self.assertEqual(list(data), ["_about", "she/her", "he/him", "they/them"])
        for name, got in list(data.items())[1:]:
            self.assertEqual(set(got), {"pieces", "outfit", "underwear"}, name)
            for said in [*got["pieces"].values(), got["outfit"], got["underwear"]]:
                self.assertEqual(clothes_lang._said(said), said, name)
                self.assertEqual(len(set(said)), len(said), name)
            for label in got["pieces"]:
                self.assertRegex(label, clothes._LABEL)

    def test_a_card_carries_the_names(self):
        kept = cards._outfits_map({"pieces": {"A": "top"}, "called": {"top": ["Dress", "<b>", "sun_dress"], "x": 3}, "pronouns": "He/Him"})
        self.assertEqual((kept["called"], kept["pronouns"]), ({"top": ["dress", "sun dress"]}, "he/him"))
        self.assertNotIn("pronouns", cards._outfits_map({"pronouns": "<script>"}))
        self.assertTrue(os.path.isfile(os.path.join(config.BASE_DIR, "portrait", "clothes.json")))


if __name__ == "__main__":
    unittest.main()
