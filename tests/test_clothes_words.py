"""Clothes from plain words (life/clothes_words.py), for portrait.clothes "both": what's
read as asking, and that it goes through the same code as change_outfit."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

from core import turnctx  # noqa: E402
from life import clothes, clothes_words, gestures  # noqa: E402
from tools import wardrobe  # noqa: E402
from web import livefeed  # noqa: E402

SETS = ["white", "cherry", "ocean", "night-sky"]
OWN = {"clothes": ["top"], "nightgown": ["nightgown"]}
PIECES = {"pieces": ["top", "tie", "bottoms", "shoes", "socks", "bra", "panties"]}
LUNA = {"pieces": ["top", "socks", "bra", "panties"], "outfit": "clothes", "outfits": list(OWN), "sets": SETS,
        "outfit_pieces": OWN}

# on a model with each piece of its own and no outfits: "on ..." or "off ...", or nothing
CASES_YOU = {
    "take off your top": "off top",
    "take your shirt off": "off top",
    "lose the tie": "off tie",
    "strip": "off dress",
    "get dressed": "on dressed",
    "put your shirt back on": "on top",
    "don't take your top off": "",
    "I took my shirt off at the beach": "",
    "turn off the lights": "",
    "take off your shoes and socks": "off shoes, socks",
    "put some clothes on": "on dressed",
    "the comic strip": "",
    "strip for me": "off dress",
    "take off your bra": "off bra",
    "take your panties off": "off panties",
    "take off your underwear": "off underwear",
    "lose the thong": "off panties",
    "put your bra back on": "on bra",
    "get naked for me": "off everything",
    "be nude for me": "off everything",
    "strip down to your underwear": "off dress",
    "the naked truth": "",
    "take off your dress": "off dress",
    "put your dress back on": "on dress",
    # 2026-12-10: no "your", and the of/off typo, the way people type
    "take off dress": "off dress",
    "remove dress please": "off dress",
    "please take of your dress for me": "off dress",
    "take care of your dress": "",
    "remove the lid": "",
}

CASES_HER = {
    "slips her top off": "off top",
    "takes off her tie": "off tie",
    "pulls her shirt back on": "on top",
    "strips down to her underwear": "off dress",
    "starts to take off her top": "",
    "tugs her skirt down": "",
    "takes off her glasses": "",
    "kicks off her shoes": "off shoes",
    "slips out of her skirt": "off bottoms",
    "slips her dress off": "off dress",
    "slides out of her dress": "off dress",
    "smooths her dress": "",
    # the piece named once, then what happens to "it" (2026-12-10, from a real reply)
    "my hands find the hem of the dress and pull it down over my shoulders. the fabric slips to the floor": "off dress",
    "slowly start unclasping the dress, letting it slide down over my shoulders": "off dress",
    "my dress slips to the floor": "off dress",
    "watches your shirt fall to the floor": "",
    "doesn't unzip her dress yet": "",
    "pulls her top over her head": "off top",
    "unhooks her bra and lets her bra fall": "off bra",
    "slips out of her panties": "off panties",
    "gets completely naked": "off everything",
    "stands there naked": "",
    # the first person, the way she writes in a roleplay
    "slides the top off over my head and lets it fall to the desk": "off top",
    "unhooks my bra and lets it fall": "off bra",
    "unclasps my bra": "off bra",
    "slips out of my shorts": "off bottoms",
    "shimmies out of my panties": "off panties",
    "pull my panties back into place": "on panties",
    "pulls my shorts back up": "on bottoms",
    "pulls my bra back on": "on bra",
    "take my top off": "off top",
    "strip down to my underwear": "off dress",
    "get completely naked": "off everything",
    "put my clothes back on": "on dressed",
    "tug my skirt down": "",
    "reaches for the waistband": "",
    "lets her hair fall": "",
    "slides my hand off your shirt": "",
    "start to take my top off": "",
    "watches you undress": "",
    "helps you get undressed": "",
    "pulls the shirt off you": "",
    "slips the tie off your neck": "",
    "don't take my top off yet": "",
    "about to slip my bra off": "",
    "slides the top off over my head and smiles at you": "off top",
}

# with a nightgown and underwear sets: (put on, take off). Many are his own, from the thought log
LUNA_YOU = {
    "put on your bra": "bra |", "put on your bra, panties, and nightgown": "bra, panties, nightgown |",
    "please put on your nightgown": "nightgown |", "put your nightie on": "nightgown |",
    "can you put on your nightgown?": "nightgown |", "are you wearing your nightgown?": "",
    "put on your ocean blue bra": "ocean blue bra |", "wear your ocean blue underwear": "ocean blue underwear |",
    "change into the cherry set": "cherry |", "switch to the night sky one": "night-sky |",
    "take off your dress and put on your nightgown": "nightgown | dress",
    "take off your dress but keep your bra on": "| dress", "take off your cherry bra": "| cherry bra",
    "remove your bra love": "| bra", "please take off your dress my love": "| dress",
    "take off your bra and panties lets see you": "| bra, panties", "take everything off": "| everything",
    "why don't you take off your dress": "| dress", "get dressed in your nightgown": "nightgown |",
    "put on some cherry lipstick": "", "switch to a white background": "", "put on some ocean sounds": "",
    "put your dress on the chair": "", "take off my shirt": "", "did you take off your bra?": "",
    "take off all your clothes": "| all your clothes", "take off everything but your bra and panties": "| everything but bra and panties",
    "wear nothing but your nightgown": "nightgown | everything", "take off your dress, leave your bra on": "| dress",
    "would you mind taking off your dress?": "| dress", "pull your panties back up": "panties |",
    "take off your dress or your bra": "", "pull your dress up": "", "change to white": "", "change to the white set": "white |",
    # about code, a page, the wires
    "remove all": "", "remove everything": "", "drop everything and listen": "", "strip out the comments": "",
    "strip the wires for me": "",
    'lets remove that top link t hat say "Skip to main content"': "",
}
LUNA_HER = {
    "I slip out of my dress and into the nightgown": "nightgown | dress",
    "I let the ocean set slide off my hips and fall to the floor": "| underwear",
    "I talked about putting on the ocean blue set without actually calling the tool": "",
    "switches into my nightgown": "nightgown |", "shedding my dress": "| dress", "stripping out of my dress": "| dress",
    "pushes my panties down my legs": "| panties", "pulls my nightgown down over my hips": "", "drops my bra on the floor": "| bra",
    "undresses you with my eyes": "", "dresses the wound": "",
    "changes into the ocean set": "ocean |", "pulls my nightie up over my head": "| nightgown",
    "the nightgown slides down to my ankles": "| nightgown", "slips the tie off your neck": "",
}


class Reading(unittest.TestCase):
    def test_pieces(self):
        for who, cases in (("you", CASES_YOU), ("agent", CASES_HER)):
            for text, want in cases.items():
                on, off = clothes_words.read(text, who, PIECES)
                self.assertEqual(" ".join(["on " + ", ".join(on)] * bool(on) + ["off " + ", ".join(off)] * bool(off)), want, text)

    def test_outfits_and_sets(self):
        for who, cases in (("you", LUNA_YOU), ("agent", LUNA_HER)):
            for text, want in cases.items():
                on, off = clothes_words.read(text, who, LUNA)
                self.assertEqual(f"{', '.join(on)} | {', '.join(off)}".strip() if on or off else "", want, text)

    def test_only_finished_actions_never_speech(self):
        # what's said between two actions, however long the first one is (it read "dress or undress" as one)
        text = ('*' + "leans in close, " * 20 + 'slowly* "I might take my dress off for you, or undress, who knows" *A smirk.* '
                "**unhooks my bra** (winks) *slips my br")
        acts = list(gestures.actions(text))
        self.assertEqual(len(acts), 3)
        self.assertEqual(acts[1:], ["A smirk.", "winks"])
        self.assertEqual([a for a in acts if any(clothes_words.read(a, "agent", LUNA))], [])

    def test_whatever_it_goes_by(self):
        """Every case above written for a he, a they, an it and a xe reads as it does for a she."""
        import re

        bodies = {("he", "him", "his"): "her", ("they", "them", "their"): "his", ("it", "it", "its"): "his", ("xe", "xem", "xyr"): "her"}
        for (they, them, their), other in bodies.items():
            own = lambda t: re.sub(r"\bherself\b", them + "self", re.sub(r"\bshe\b", they, re.sub(r"\bher\b", their, t)))
            with mock.patch("config.AGENT_PRONOUNS", (they, them, their)):
                for cases, got in ((CASES_HER, PIECES), (LUNA_HER, LUNA)):
                    for said in cases:
                        with mock.patch("config.AGENT_PRONOUNS", None):
                            want = clothes_words.read(said, "agent", got)
                        self.assertEqual(clothes_words.read(own(said), "agent", got), want, own(said))
                for said in (f"pulls {other} top over {other} head", f"unhooks {other} bra", f"slips out of {other} bra"):
                    self.assertEqual(clothes_words.read(said, "agent", PIECES), ([], []), said)          # somebody else's

    def test_said_in_the_first_person(self):
        self.assertEqual(clothes_words.read("slips the top off my shoulders", "agent", PIECES), ([], ["top"]))
        self.assertEqual(clothes_words.read("slips the tie off your neck", "agent", PIECES), ([], []))
        with mock.patch("config.AGENT_PRONOUNS", ("he", "him", "his")):
            self.assertEqual(clothes_words.read("strips down to his boxers", "agent", {"pieces": ["shirt", "boxers"]}), ([], ["dress"]))
            self.assertEqual(clothes_words.read("kicks off his boxers", "agent", {"pieces": ["shirt", "boxers"]}), ([], ["boxers"]))
        # a stray star (566-583 in the log): nothing said becomes an action
        self.assertEqual(gestures.actions("~gasp* I slip my dress off, it *is* fancy *smiles*"), ["is", "smiles"])


class Both(unittest.TestCase):
    def setUp(self):
        self.sent, self.mode, self.mood, self.tame = [], "both", {}, False
        for p in (mock.patch.dict(clothes._state), mock.patch.dict(clothes._wanted), mock.patch.dict(clothes._going, look={}),
                  mock.patch.object(clothes, "_tame", lambda: self.tame), mock.patch.object(clothes, "saved", lambda m: None),
                  mock.patch.object(clothes, "mode", lambda: self.mode), mock.patch.object(gestures, "from_asides", lambda t: None),
                  mock.patch("mind.mood.portrait_state", lambda: self.mood),
                  mock.patch.object(livefeed, "portrait_open", lambda: True),
                  mock.patch.object(livefeed, "emit", lambda kind, **d: self.sent.append((d["outfit"], d["set"], sorted(d["off"]))))):
            p.start()
            self.addCleanup(p.stop)
        self.on_her()

    def on_her(self, outfit="clothes", off=()):
        clothes._going["look"] = {}
        clothes.note("partly" if off else "dressed", list(off), OWN[outfit] + ["socks", "bra", "panties"], "cherry", SETS,
                     outfit=outfit, outfits=list(OWN), not_tame=["nightgown"], outfit_pieces=OWN)
        self.sent.clear()

    def turn(self, text, reply="", call=None, **fields):
        with turnctx.begin(**{"source": "typed", **fields}):
            gestures.new_turn()
            clothes_words.from_user(text)
            said = wardrobe._change_outfit(**call) if call else ""
            for i in range(0, len(reply) + 7, 7):                # as it streams
                gestures.from_tags(reply[:i])
        return said

    def test_the_users_words(self):
        self.turn("take off your bra")
        self.assertEqual(self.sent, [("clothes", "cherry", ["bra"])])
        self.on_her(off=("top", "bra", "panties"))
        self.turn("put on your bra")                             # one piece at a time
        self.assertEqual(self.sent, [("clothes", "cherry", ["panties", "top"])])

    def test_only_in_both(self):
        for self.mode in ("model", "tags", "off"):
            self.turn("take off your bra", "*unhooks my bra*")
            self.assertEqual(self.sent, [], self.mode)

    def test_the_tool_agrees(self):
        # the page took the dress off and the tool then said nothing had changed (2026-12-25)
        said = self.turn("take off your dress", "*slips my dress off*", call={"take_off": "dress"})
        self.assertEqual(self.sent, [("clothes", "cherry", ["top"])])
        self.assertEqual(said, "It's already like that. You have on: socks, cherry bra, cherry panties.")
        # and asked for one thing, it can add to it while that's still going on
        self.on_her()
        self.turn("take off your dress", call={"take_off": "socks"})
        self.assertEqual(self.sent[-1], ("clothes", "cherry", ["socks", "top"]))

    def test_the_reply(self):
        self.turn("what a day", "Mm. *unhooks my bra* Better.")
        self.assertEqual(self.sent, [("clothes", "cherry", ["bra"])])
        self.on_her()                                            # its own call: the reply is telling it
        self.turn("get comfy", "*I slip out of my dress and into the nightgown* *unhooks my bra*", call={"wear": "nightgown"})
        self.assertEqual(self.sent, [("nightgown", "cherry", [])])

    def test_a_draft_nobody_sees(self):
        # the second look and the votes write whole replies that are never shown
        from llm.streaming import _Narrator

        with turnctx.begin(source="typed"):
            gestures.new_turn()
            for shown, want in ((None, 0), (lambda s: None, 1)):
                say = _Narrator(shown)
                for piece in ("Mm. *unhooks", " my bra", "* Better."):
                    say.feed(piece)
                self.assertEqual(len(self.sent), want)

    def test_telling_how_it_went_on(self):
        self.on_her(off=("bra",))
        self.turn("please put your bra on", "*pulls the bra over my head, adjusting the straps*")     # 992
        self.assertEqual(self.sent, [("clothes", "cherry", [])])
        self.on_her()
        self.turn("put on your nightgown", "*slips out of my dress* *and slips the nightgown on*")
        self.assertEqual(self.sent, [("nightgown", "cherry", [])])
        self.on_her()                                            # a no in the reply still counts
        self.turn("take off your dress", "No. *pulls my dress back on*")
        self.assertEqual(self.sent[-1], ("clothes", "cherry", []))

    def test_whose_words(self):
        for fields in ({"source": "twitch", "private": False}, {"speaker": "Sam"}, {"source": "job:x", "job": "x"}):
            self.turn("take off your bra", "*unhooks my bra*", **fields)
            self.assertEqual(self.sent, [], fields)
        for self.mood in ({"tags": ["grudge"]}, {"tags": ["calm", "cool"]}, {"hold": "sulk"}):
            self.turn("take off your bra")
            self.assertEqual(self.sent, [], self.mood)
        self.turn("put on your nightgown")                       # putting on is fine in any mood
        self.assertEqual(len(self.sent), 1)
        self.on_her()
        self.mood, self.tame = {}, True
        self.turn("take off your bra", "*unhooks my bra*")
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
