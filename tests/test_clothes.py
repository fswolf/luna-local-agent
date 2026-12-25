"""Her clothes on a human model: the page's report (life/clothes.py and
POST /portrait/outfit), her situation line, /outfit, and the plain-words
parser (portrait/viewer/clothes_talk.js, run through node when it's there)."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

from life import clothes  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def reset():
    clothes._state.update(wearing="", off=[], pieces=[], at=0.0, outfit="", outfits=[], not_tame=[], outfit_pieces={})


class Report(unittest.TestCase):
    def setUp(self):
        reset()
        self.open = mock.patch("web.livefeed.watching", return_value=True)
        self.open.start()

    def tearDown(self):
        self.open.stop()

    def test_dressed_and_no_pieces_say_nothing(self):
        for wearing in ("dressed", "none"):
            self.assertTrue(clothes.note(wearing))
            self.assertEqual(clothes.describe(), "")
        reset()
        self.assertEqual(clothes.describe(), "")              # nothing reported yet

    def test_tags_in_her_underwear(self):
        clothes.note("underwear", ["top", "bottoms"], ["top", "bottoms", "bra", "panties"])
        with mock.patch.object(clothes, "mode", return_value="tags"), mock.patch("mind.mood.tame", return_value=[]), \
             mock.patch.object(clothes, "TAGS_OFFERED", 10), mock.patch.object(clothes, "_in_the_mood", return_value=True):
            got = clothes.offered()
        self.assertIn("dress", got)
        self.assertIn("bra_off", got)
        self.assertIn("panties_off", got)
        self.assertNotIn("undress", got)
        self.assertIn("top_on", got)

    def test_taking_off_only_offered_in_the_mood(self):
        clothes.note("partly", ["top"], ["top", "tie", "bottoms"])
        tags = (mock.patch.object(clothes, "mode", return_value="tags"), mock.patch("mind.mood.tame", return_value=[]),
                mock.patch.object(clothes, "TAGS_OFFERED", 10))
        for p in tags:
            p.start()
        try:
            for keen in (False, True):                       # mood.lewd_allowed(): aroused and up
                with mock.patch("mind.mood.lewd_allowed", return_value=keen):
                    got = clothes.offered()
                self.assertIn("dress", got)                    # putting things on is always there
                self.assertIn("top_on", got)
                self.assertEqual("undress" in got, keen)
                self.assertEqual("tie_off" in got, keen)
            with mock.patch("mind.mood.lewd_allowed", side_effect=RuntimeError):
                self.assertNotIn("undress", clothes.offered())
            with mock.patch("mind.mood.lewd", return_value=False), \
                 mock.patch("config.MOOD_ENABLED", False):
                self.assertIn("undress", clothes.offered())   # mood off: nothing to go by, offered
        finally:
            for p in tags:
                p.stop()

    def test_bare(self):
        clothes.note("bare", ["top", "tie", "bra", "panties"], ["top", "tie", "bra", "panties"])
        self.assertEqual(clothes.describe(), "Wearing: nothing, your clothes and underwear are off")

    def test_underwear_and_partly(self):
        clothes.note("underwear", ["top", "tie", "bottoms"])
        self.assertIn("underwear", clothes.describe())
        clothes.note("partly", ["top", "tie"])
        self.assertEqual(clothes.describe(), "Wearing: your clothes, without your top and tie")

    def test_junk_refused(self):
        self.assertFalse(clothes.note("naked"))
        self.assertTrue(clothes.note("partly", ["top", "<script>", "x" * 40, "tie"]))
        self.assertEqual(clothes.current()["off"], ["top", "tie"])

    def test_closed_portrait_is_stale(self):
        clothes.note("underwear", ["top"])
        with mock.patch("web.livefeed.watching", return_value=False):
            self.assertEqual(clothes.describe(), "")

    def test_situation_names_the_set(self):
        with mock.patch.object(clothes, "_open", return_value=True):
            clothes.note("underwear", [], ["top", "bra", "panties"], "mint", ["white", "mint"])
            self.assertIn("just your underwear (the mint set)", clothes.describe())
            clothes.note("partly", ["top"], ["top", "bra", "panties"], "mint", ["white", "mint"])
            self.assertIn("without your top (underwear: the mint set)", clothes.describe())
            clothes.note("partly", ["tie"], ["tie", "top", "bra"], "mint", ["white", "mint"])
            self.assertEqual(clothes.describe(), "Wearing: your clothes, without your tie (underwear: the mint set)")
            clothes.note("dressed", [], ["top", "bra", "panties"], "mint", ["white", "mint"])
            self.assertEqual(clothes.describe(), "Wearing: your clothes (underwear: the mint set)")
            with mock.patch.object(clothes, "_tame", return_value=True):
                self.assertEqual(clothes.describe(), "")               # streaming: not every turn
            clothes.note("partly", ["bra"], ["top", "bra", "panties"], "mint", ["white", "mint"])
            self.assertEqual(clothes.describe(), "Wearing: your clothes, without your bra")
            clothes.note("dressed", [], ["top"], "", [])                # no sets: dressed says nothing
            self.assertEqual(clothes.describe(), "")
            clothes.note("underwear", [], ["bra", "panties"], "", [])   # no sets: as before
            self.assertEqual(clothes.describe(), "Wearing: just your underwear, your clothes are off")

    def test_situation_line(self):
        from mind import situation

        clothes.note("partly", ["top"])
        self.assertIn("without your top", situation._clothes())


class Command(unittest.TestCase):
    def test_outfit_sends_to_the_portrait(self):
        from commands import portrait

        with mock.patch("web.livefeed.emit") as emit, mock.patch("ui.add_message"):
            self.assertTrue(portrait.handle("/outfit underwear"))
            emit.assert_called_with("outfit", wear="underwear")
            self.assertTrue(portrait.handle("/outfit off top"))
            emit.assert_called_with("outfit", off=["top"])
            emit.reset_mock()
            self.assertTrue(portrait.handle("/outfit sideways"))
            emit.assert_not_called()

    def test_outfit_wear(self):
        from commands import portrait

        clothes.note("dressed", [], ["top", "bra"], outfit="clothes", outfits=["clothes", "nightgown"],
                     not_tame=["nightgown"])
        try:
            with mock.patch("web.livefeed.emit") as emit, mock.patch("ui.add_message"), \
                    mock.patch("web.livefeed.watching", return_value=True):
                with mock.patch("mind.mood.tame", return_value=[]):
                    self.assertTrue(portrait.handle("/outfit wear nightgown"))
                    emit.assert_called_with("outfit", outfit="nightgown", show=True)
                    emit.reset_mock()
                    portrait.handle("/outfit wear pyjamas")
                    emit.assert_not_called()
                with mock.patch("mind.mood.tame", return_value=["twitch"]):
                    portrait.handle("/outfit wear nightgown")
                    emit.assert_not_called()                  # not on a stream with lewd off
            # the portrait closed and nothing reported since Luna started: the saved record has the outfits
            reset()
            rec = {"wearing": "dressed", "off": [], "pieces": ["top"], "set": "", "sets": [], "outfit": "clothes",
                   "outfits": ["clothes", "nightgown"], "not_tame": ["nightgown"]}
            with mock.patch.object(clothes, "saved", return_value=rec), mock.patch("ui.add_message"), \
                    mock.patch("mind.mood.tame", return_value=[]), mock.patch.object(clothes, "wear_outfit") as wear:
                portrait.handle("/outfit wear nightgown")
                wear.assert_called_with("nightgown")
        finally:
            reset()

    def test_underwear_sets(self):
        from commands import portrait

        clothes.note("underwear", [], ["bra", "panties"], "white", ["white", "mint", "midnight"])
        self.assertEqual((clothes.current()["set"], clothes.current()["sets"]), ("white", ["white", "mint", "midnight"]))
        with mock.patch("web.livefeed.emit") as emit, mock.patch("ui.add_message") as say, \
                mock.patch.object(clothes, "_open", return_value=False):
            portrait.handle("/outfit set mint")
            emit.assert_not_called()
            self.assertIn("isn't open", say.call_args[0][1])
        with mock.patch("web.livefeed.emit") as emit, mock.patch("ui.add_message") as say, \
                mock.patch.object(clothes, "_open", return_value=True):
            portrait.handle("/outfit set mint")
            emit.assert_called_with("outfit", set="mint")
            emit.reset_mock()
            portrait.handle("/outfit set plaid")
            emit.assert_not_called()
            self.assertIn("No set called plaid", say.call_args[0][1])
            portrait.handle("/outfit set")
            self.assertIn("Sets: white, mint, midnight", say.call_args[0][1])
        clothes.note("dressed", [], ["top"])                  # an older page: the sets stay as reported
        self.assertEqual(clothes.current()["sets"], ["white", "mint", "midnight"])
        clothes.note("dressed", [], ["top"], "", [])          # a model without sets
        self.assertEqual(clothes.current()["sets"], [])

    def test_outfit_says_what_it_did(self):
        from commands import portrait

        with mock.patch("web.livefeed.emit"), mock.patch("ui.add_message") as say, \
                mock.patch("mind.mood.tame", return_value=[]):
            portrait.handle("/outfit dressed")
            self.assertEqual(say.call_args[0][1], "Getting her dressed.")
            portrait.handle("/outfit on top")
            self.assertEqual(say.call_args[0][1], "Putting her top back on.")
            portrait.handle("/outfit off tie")
            self.assertEqual(say.call_args[0][1], "Taking off her tie.")
            self.assertNotIn("tame", " ".join(c[0][1] for c in say.call_args_list))

    def test_tame_mode_holds_undressing_only(self):
        from commands import portrait

        with mock.patch("web.livefeed.emit") as emit, mock.patch("ui.add_message") as say, \
                mock.patch("mind.mood.tame", return_value=["twitch"]):
            portrait.handle("/outfit off top")
            emit.assert_not_called()
            self.assertIn("tame mode while twitch is live", say.call_args[0][1])
            portrait.handle("/outfit underwear")
            emit.assert_not_called()
            portrait.handle("/outfit dressed")
            emit.assert_called_with("outfit", wear="dressed")
            self.assertEqual(say.call_args[0][1], "Getting her dressed.")

    def test_rave_set(self):
        from commands import portrait

        with mock.patch("web.livefeed.emit") as emit, mock.patch("ui.add_message"), \
                mock.patch.dict(portrait._rave, on=False):
            self.assertTrue(portrait.handle("/rave"))
            emit.assert_any_call("prop", name="pacifier", on=True)
            emit.assert_any_call("prop", name="glowstick_pink", on=True)
            self.assertTrue(portrait.handle("/rave"))
            emit.assert_called_with("prop", name="glowstick_pink", on=False)

    def test_blanket_on_off_and_toggle(self):
        from commands import portrait

        with mock.patch("web.livefeed.emit") as emit, mock.patch("ui.add_message"), \
                mock.patch.dict(portrait._blanket, on=False):
            self.assertTrue(portrait.handle("/blanket on"))
            emit.assert_called_with("prop", name="blanket", on=True)
            self.assertTrue(portrait.handle("/blanket"))
            emit.assert_called_with("prop", name="blanket", on=False)
            self.assertTrue(portrait.handle("/blanket"))
            emit.assert_called_with("prop", name="blanket", on=True)
            self.assertTrue(portrait.handle("/blanket off"))
            emit.assert_called_with("prop", name="blanket", on=False)


class Endpoint(unittest.TestCase):
    def setUp(self):
        from web import livefeed

        reset()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), livefeed._Handler)
        self.port = self.server.server_address[1]
        self.patch = mock.patch.object(livefeed, "port", return_value=self.port)
        self.patch.start()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.patch.stop()

    def post(self, body, kind="application/json", origin=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": kind, "Host": f"127.0.0.1:{self.port}"}
        if origin:
            headers["Origin"] = origin
        c.request("POST", "/portrait/outfit", body=body, headers=headers)
        status = c.getresponse().status
        c.close()
        return status

    def test_only_json_from_her_own_page(self):
        self.assertEqual(self.post(json.dumps({"wearing": "partly", "off": ["top"]})), 204)
        self.assertEqual(clothes.current()["off"], ["top"])
        self.assertEqual(self.post(json.dumps({"wearing": "partly", "off": ["top"], "pieces": ["top", "tie"]})), 204)
        self.assertEqual(clothes.current()["pieces"], ["top", "tie"])
        self.assertEqual(self.post("wearing=underwear", kind="application/x-www-form-urlencoded"), 400)
        self.assertEqual(self.post(json.dumps({"wearing": "underwear"}), origin="http://evil.example"), 403)
        self.assertEqual(clothes.current()["wearing"], "partly")


class Tags(unittest.TestCase):
    """Structured choices: [top_off], [undress], [dress], tied to portrait.gestures."""

    def setUp(self):
        reset()
        from life import gestures

        gestures.new_turn()
        self.patches = [mock.patch("web.livefeed.watching", return_value=True),
                        mock.patch("mind.mood.tame", return_value=False),
                        mock.patch.object(gestures, "_three_d", return_value=True),
                        mock.patch.object(gestures, "offered", return_value=["wave", "hug"]),
                        mock.patch.object(gestures, "clips", return_value=[]),
                        mock.patch("mind.mood.lewd_allowed", return_value=True)]   # the full menu
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def setting(self, gestures="keywords", clothes_mode="gestures"):
        return mock.patch.multiple("config", PORTRAIT_GESTURES=gestures, PORTRAIT_CLOTHES=clothes_mode, create=True)

    def test_mode_follows_gestures(self):
        for g, want in (("tags", "tags"), ("meaning", "keywords"), ("keywords", "keywords"), ("off", "off")):
            with self.setting(g):
                self.assertEqual(clothes.mode(), want, g)
        with self.setting("tags", "keywords"):
            self.assertEqual(clothes.mode(), "keywords")
        with self.setting("off", "tags"):
            self.assertEqual(clothes.mode(), "tags")

    def test_offered_fits_what_she_has_on(self):
        clothes.note("dressed", [], ["top", "tie", "bottoms"])
        with self.setting("tags"):
            self.assertEqual(clothes.offered(), ["undress", "top_off", "tie_off", "bottoms_off"])
            self.assertEqual(clothes.offered(private=False), [])       # stream chat, a guest
            clothes.note("partly", ["top"], ["top", "tie", "bottoms"])
            self.assertEqual(clothes.offered(), ["dress", "undress", "tie_off", "bottoms_off"])
            clothes.note("underwear", ["top", "tie", "bottoms"], ["top", "tie", "bottoms"])
            self.assertEqual(clothes.offered(), ["dress", "top_on", "tie_on", "bottoms_on"])
            with mock.patch("mind.mood.tame", return_value=True):
                self.assertEqual(clothes.offered(), ["dress", "top_on", "tie_on", "bottoms_on"])
        with self.setting("keywords"):
            self.assertEqual(clothes.offered(), [])
        clothes.note("none")
        with self.setting("tags"):
            self.assertEqual(clothes.offered(), [])                    # the robot

    def test_one_prompt_line(self):
        from life import gestures

        clothes.note("dressed", [], ["top", "tie"])
        with self.setting("tags"):
            line = gestures.prompt_line()
            self.assertIn("[wave] [hug] [undress] [top_off] [tie_off]", line)
            self.assertEqual(line.count("\n"), 1)
        with self.setting("keywords", "tags"):
            self.assertIn("[undress]", gestures.prompt_line())
            self.assertNotIn("[wave]", gestures.prompt_line())
        with self.setting("keywords"):
            self.assertEqual(gestures.prompt_line(), "")

    def test_tag_goes_to_the_page_and_is_cut(self):
        from life import gestures

        clothes.note("dressed", [], ["top", "tie"])
        with self.setting("tags"), mock.patch("web.livefeed.emit") as emit:
            gestures.from_tags("Fine, fine. [top_off] Happy now? [wave]")
            emit.assert_any_call("outfit", src="tag", off=["top"])
            emit.assert_any_call("gesture", name="wave", src="tag")
            emit.reset_mock()
            gestures.from_tags("Fine, fine. [top_off] Happy now? [wave] [dress]")   # streamed again: once each
            emit.assert_called_once_with("outfit", src="tag", wear="dressed")
            self.assertEqual(gestures.strip("Okay [undress] there."), "Okay there.")
            self.assertEqual(gestures.strip("Okay [tie_o"), "Okay ")
        gestures.new_turn()
        with self.setting("off", "off"), mock.patch("web.livefeed.emit") as emit:
            gestures.from_tags("[top_off]")
            emit.assert_not_called()


class UndressGestures(unittest.TestCase):
    """Gestures that take a piece off at a moment (tie_off, top_off, bottoms_off)."""

    def test_studio_saves_clothes_checked(self):
        from web import livefeed

        k = [[0, {"rightHand": [0, 0, 0]}]]
        _n, text = livefeed.gesture_file({"name": "s", "keys": k, "clothes": [
            {"at": 1.5, "off": ["top", "<b>"]}, {"at": 2, "on": ["tie"]}, {"at": 3, "off": []}, "junk"]})
        self.assertIn('clothes: [{"at": 1.5, "off": ["top"]}, {"at": 2.0, "on": ["tie"]}]', text.replace("2,", "2.0,"))

    def test_built_ins_take_off_what_they_say(self):
        from life import gestures

        found = gestures.builtin()
        for name, piece in (("tie_off", "tie"), ("top_off", "top"), ("bottoms_off", "bottoms")):
            self.assertIn(name, found)
            self.assertFalse(found[name]["about"], name)          # never offered as a move of its own
            with open(os.path.join(HERE, "portrait", "gestures", name + ".js"), encoding="utf-8") as f:
                # hand-written (off: ['top']) or saved by the studio ("off": ["top"])
                # (the studio saves one entry per piece: {"at": 2.05, "off": ["top"]}, ...)
                self.assertRegex(f.read(), r"clothes: \[.*\"?off\"?: ?\[[^\]]*['\"]%s['\"]" % piece)


@unittest.skipUnless(shutil.which("node"), "node isn't installed")
class FaceChannels(unittest.TestCase):
    """A face track that starts later than 0 (blush from 2.4 s, in the undress
    gestures) gave NaN before its first point, and the face mesh vanished."""

    def test_no_nan_before_the_first_point(self):
        with open(os.path.join(HERE, "portrait", "viewer", "gestures.js"), encoding="utf-8") as f:
            src = f.read()
        ease = src[src.index("const ease ="):].split("\n", 1)[0]
        fn = src[src.index("export function sampleScalar"):]
        fn = fn[:fn.index("\n}\n") + 3].replace("export ", "")
        script = ease + "\n" + fn + """
const tr = [[2.4, 0], [3.0, 0.5], [4.4, 0.4]];
console.log(JSON.stringify([0, 1, 2.4, 2.7, 3.0, 9].map(t => sampleScalar(tr, t))));"""
        out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)
        self.assertEqual(out[:3], [0, 0, 0])
        self.assertTrue(0 < out[3] < 0.5)
        self.assertEqual(out[4:], [0.5, 0.4])


CASES_YOU = {
    "take off your top": {"off": ["top"]},
    "take your shirt off": {"off": ["top"]},
    "lose the tie": {"off": ["tie"]},
    "strip": {"wear": "underwear"},
    "get dressed": {"wear": "dressed"},
    "put your shirt back on": {"on": ["top"]},
    "don't take your top off": None,
    "I took my shirt off at the beach": None,
    "turn off the lights": None,
    "take off your shoes and socks": {"off": ["shoes", "socks"]},
    "put some clothes on": {"wear": "dressed"},
    "the comic strip": None,
    "strip for me": {"wear": "underwear"},
    "take off your bra": {"off": ["bra"]},
    "take your panties off": {"off": ["panties"]},
    "take off your underwear": {"off": ["bra", "panties"]},
    "lose the thong": {"off": ["panties"]},
    "put your bra back on": {"on": ["bra"]},
    "get naked for me": {"wear": "bare"},
    "be nude for me": {"wear": "bare"},
    "strip down to your underwear": {"wear": "underwear"},
    "the naked truth": None,
    "take off your dress": {"off": ["top", "bottoms"]},
    "put your dress back on": {"on": ["top", "bottoms"]},
    # 2026-12-10: no "your", and the of/off typo, the way people type
    "take off dress": {"off": ["top", "bottoms"]},
    "remove dress please": {"off": ["top", "bottoms"]},
    "please take of your dress for me": {"off": ["top", "bottoms"]},
    "take care of your dress": None,
    "remove the lid": None,
}
CASES_HER = {
    "slips her top off": {"off": ["top"]},
    "takes off her tie": {"off": ["tie"]},
    "pulls her shirt back on": {"on": ["top"]},
    "strips down to her underwear": {"wear": "underwear"},
    "starts to take off her top": None,
    "tugs her skirt down": None,
    "takes off her glasses": None,
    "kicks off her shoes": {"off": ["shoes"]},
    "slips out of her skirt": {"off": ["bottoms"]},
    "slips her dress off": {"off": ["top", "bottoms"]},
    "slides out of her dress": {"off": ["top", "bottoms"]},
    "smooths her dress": None,
    # the piece named once, then what happens to "it" (2026-12-10, from a real reply)
    "my hands find the hem of the dress and pull it down over my shoulders. the fabric slips to the floor": {"off": ["top", "bottoms"]},
    "slowly start unclasping the dress, letting it slide down over my shoulders": {"off": ["top", "bottoms"]},
    "my dress slips to the floor": {"off": ["top", "bottoms"]},
    "watches your shirt fall to the floor": None,
    "doesn't unzip her dress yet": None,
    "pulls her top over her head": {"off": ["top"]},
    "unhooks her bra and lets her bra fall": {"off": ["bra"]},
    "slips out of her panties": {"off": ["panties"]},
    "gets completely naked": {"wear": "bare"},
    "stands there naked": None,
    # the first person, the way she writes in a roleplay
    "slides the top off over my head and lets it fall to the desk": {"off": ["top"]},
    "unhooks my bra and lets it fall": {"off": ["bra"]},
    "unclasps my bra": {"off": ["bra"]},
    "slips out of my shorts": {"off": ["bottoms"]},
    "shimmies out of my panties": {"off": ["panties"]},
    "pull my panties back into place": {"on": ["panties"]},
    "pulls my shorts back up": {"on": ["bottoms"]},
    "pulls my bra back on": {"on": ["bra"]},
    "take my top off": {"off": ["top"]},
    "strip down to my underwear": {"wear": "underwear"},
    "get completely naked": {"wear": "bare"},
    "put my clothes back on": {"wear": "dressed"},
    "tug my skirt down": None,
    "reaches for the waistband": None,
    "lets her hair fall": None,
    "slides my hand off your shirt": None,
    "start to take my top off": None,
    "watches you undress": None,
    "helps you get undressed": None,
    "pulls the shirt off you": None,
    "slips the tie off your neck": None,
    "don't take my top off yet": None,
    "about to slip my bra off": None,
    "slides the top off over my head and smiles at you": {"off": ["top"]},
}


@unittest.skipUnless(shutil.which("node"), "node isn't installed")
class Words(unittest.TestCase):
    def run_js(self, fn, cases):
        path = os.path.join(HERE, "portrait", "viewer", "clothes_talk.js")
        script = (f"import(process.argv[1]).then(m => {{ const out = {{}}; "
                  f"for (const c of JSON.parse(process.argv[2])) out[c] = m.{fn}(c); console.log(JSON.stringify(out)); }});")
        return json.loads(subprocess.run(["node", "-e", script, "file://" + path, json.dumps(list(cases))],
                                         capture_output=True, text=True, check=True, timeout=30).stdout)

    def test_you(self):
        got = self.run_js("clothesAsked", CASES_YOU)
        for text, want in CASES_YOU.items():
            self.assertEqual(got[text], want, text)

    def test_her(self):
        got = self.run_js("clothesActed", CASES_HER)
        for text, want in CASES_HER.items():
            self.assertEqual(got[text], want, text)

    def run_with(self, fn, cases, extra):
        path = os.path.join(HERE, "portrait", "viewer", "clothes_talk.js")
        script = (f"import(process.argv[1]).then(m => {{ const out = {{}}, x = JSON.parse(process.argv[3]); "
                  f"for (const c of JSON.parse(process.argv[2])) out[c] = m.{fn}(c, x); console.log(JSON.stringify(out)); }});")
        return json.loads(subprocess.run(["node", "-e", script, "file://" + path, json.dumps(list(cases)), json.dumps(extra)],
                                         capture_output=True, text=True, check=True, timeout=30).stdout)

    def test_the_nightgown_and_the_models_own_labels(self):
        # 2026-12-25: "take off your nightgown" did nothing - "gown" was a whole word, and meant top and bottoms
        labels = ["nightgown", "bra", "panties", "socks", "jacket"]
        you = {"take off your nightgown": {"off": ["nightgown"]}, "take off your nightie": {"off": ["nightgown"]},
               "put your nightgown back on": {"on": ["nightgown"]}, "lose the jacket": {"off": ["jacket"]},
               "take off your dress": {"off": ["top", "bottoms"]}}     # portrait.js: the nightgown, in it
        got = self.run_with("clothesAsked", you, labels)
        for text, want in you.items():
            self.assertEqual(got[text], want, text)
        her = {"slips her nightgown off": {"off": ["nightgown"]},
               "the nightgown slides down to my ankles": {"off": ["nightgown"]},
               "pulls my nightie up over my head": {"off": ["nightgown"]}}
        got = self.run_with("clothesActed", her, labels)
        for text, want in her.items():
            self.assertEqual(got[text], want, text)

    def test_an_outfit_or_set_by_name(self):
        names = {"outfits": ["clothes", "nightgown"], "sets": ["white", "cherry", "ocean", "night-sky"]}
        cases = {"please put on your nightgown": {"outfit": "nightgown"},
                 "put your nightie on": {"outfit": "nightgown"},
                 "put on your ocean underwear": {"set": "ocean"},
                 "wear your ocean blue underwear": {"set": "ocean"},
                 "put on your ocean blue bra": {"set": "ocean"},          # the whole set: bra and panties go together
                 "change into the cherry set": {"set": "cherry"},
                 "switch to the night sky one": {"set": "night-sky"},
                 "put your clothes back on": {"outfit": "clothes"},
                 "can you put on your nightgown?": {"outfit": "nightgown"},
                 "put on your white shirt": None,                         # a white shirt isn't the white set
                 "are you wearing your nightgown?": None,
                 "don't put on your nightgown": None,
                 "put your top back on": None}                            # a piece: clothesAsked's
        got = self.run_with("wearAsked", cases, names)
        for text, want in cases.items():
            self.assertEqual(got[text], want, text)



@unittest.skipUnless(shutil.which("node"), "node isn't installed")
class Pieces(unittest.TestCase):
    """portrait/viewer/outfits.js on a stand-in model: underwear (bra, panties)
    stays on for 'underwear' and comes off for 'bare'; a model without it is
    as before. Labels from <model>.outfits.json."""

    def run_js(self, materials, names, steps, extra=None, shown=False):
        path = os.path.join(HERE, "portrait", "viewer", "outfits.js")
        script = r"""
const [path, mats, names, steps] = [process.argv[1], ...process.argv.slice(2, 5).map(JSON.parse)];
class V { constructor(){this.x=0;this.y=0;this.z=0;} fromBufferAttribute(a,i){this.x=a.x[i];this.y=a.y[i];return this;} applyMatrix4(){return this;} }
const THREE = { Vector3: V };
const meshes = mats.map((m, i) => ({ isMesh: true, visible: true, material: { name: m },
  geometry: { index: { count: 300 }, attributes: { position: { count: 2, x: [-0.2, 0.2], y: [1.0 - i * 0.01, 1.0 - i * 0.01] } } },
  updateWorldMatrix(){}, matrixWorld: null }));
const vrm = { scene: { traverse: f => meshes.forEach(f) }, humanoid: { getNormalizedBoneNode: () => null } };
const extra = JSON.parse(process.argv[5] || '{}');
global.fetch = async () => ({ ok: true, json: async () => ({ pieces: names, ...extra }) });
import(path).then(async m => {
  const o = await m.createOutfits({ THREE, vrm, url: 'x.vrm' });
  const out = [], seen = [];
  const shown = () => mats.filter((n, i) => meshes[i].visible).map(n => (names[Object.keys(names).find(k => n.includes(k))] || n));
  seen.push(shown());
  for (const [fn, ...args] of steps) { o[fn](...args); out.push(o.state()); seen.push(shown()); }
  console.log(JSON.stringify(process.argv[6] ? seen : out));
});"""
        res = subprocess.run(["node", "-e", script, "file://" + path, json.dumps(materials), json.dumps(names),
                              json.dumps(steps), json.dumps(extra or {}), "1" if shown else ""],
                             capture_output=True, text=True, check=True, timeout=30)
        return json.loads(res.stdout)

    def test_underwear_pieces(self):
        mats = ["N00_010_01_Onepiece_00_CLOTH_01 (Instance)", "N00_010_01_Onepiece_00_CLOTH_02 (Instance)",
                "N00_090_00_Underwear_Bra_CLOTH", "N00_090_00_Underwear_Panties_CLOTH"]
        names = {"CLOTH_01": "top", "CLOTH_02": "bottoms", "Underwear_Bra": "bra", "Underwear_Panties": "panties"}
        got = self.run_js(mats, names, [["wear", "underwear"], ["set", "bra", False], ["wear", "bare"],
                                        ["set", "bra", True], ["wear", "dressed"]])
        self.assertEqual(got, ["underwear", "partly", "bare", "partly", "dressed"])

    def test_underwear_hidden_under_clothes(self):
        # it pokes through the shorts: hidden while what covers it is on, still worn
        mats = ["N00_010_01_Onepiece_00_CLOTH_01 (Instance)", "N00_010_01_Onepiece_00_CLOTH_02 (Instance)",
                "N00_090_00_Underwear_Bra_CLOTH", "N00_090_00_Underwear_Panties_CLOTH"]
        names = {"CLOTH_01": "top", "CLOTH_02": "bottoms", "Underwear_Bra": "bra", "Underwear_Panties": "panties"}
        steps = [["set", "bottoms", False], ["set", "top", False], ["set", "bottoms", True], ["wear", "dressed"]]
        self.assertEqual(self.run_js(mats, names, steps, shown=True), [
            ["top", "bottoms"],                                   # dressed: nothing under shows
            ["top", "panties"],                                   # shorts off: the panties show
            ["bra", "panties"],
            ["bottoms", "bra"],                                   # shorts back on: the panties go under
            ["top", "bottoms"]])
        self.assertEqual(self.run_js(mats, names, steps), ["partly", "underwear", "partly", "dressed"])
        # the file says what covers what: a skirt you can see up doesn't hide them
        self.assertEqual(self.run_js(mats, names, [], {"covers": {"top": ["bra"]}}, shown=True),
                         [["top", "bottoms", "panties"]])
        self.assertEqual(self.run_js(mats, names, [], {"covers": {}}, shown=True),
                         [["top", "bottoms", "bra", "panties"]])

    def test_cat_ears_are_hers_underwear_is_clothing(self):
        mats = ["Accessory_CatEar_01_CLOTH (Instance)", "N00_090_00_Underwear_Bra_CLOTH"]
        got = self.run_js(mats, {"Underwear_Bra": "bra"}, [["wear", "bare"]])
        self.assertEqual(got, ["bare"])          # one piece, the bra: the ears never came off

    def test_without_underwear_as_before(self):
        mats = ["N00_010_01_Onepiece_00_CLOTH_01 (Instance)"]
        got = self.run_js(mats, {"CLOTH_01": "top"}, [["wear", "underwear"], ["wear", "bare"]])
        self.assertEqual(got, ["underwear", "underwear"])

    def test_a_model_that_isnt_vroid_named_in_its_file(self):
        # materials with no VRoid naming at all: only the file says they're clothes
        mats = ["Body", "Jacket", "Skirt_mat", "Bra", "Hair"]
        names = {"Jacket": "top", "Skirt": "bottoms", "Bra": "bra"}
        got = self.run_js(mats, names, [["wear", "underwear"], ["wear", "bare"], ["wear", "dressed"]])
        self.assertEqual(got, ["underwear", "bare", "dressed"])          # body and hair never came off
        self.assertEqual(self.run_js(["Body", "Jacket"], {}, [["wear", "bare"]]), ["dressed"])   # no file: nothing to take off
        # a name is a whole word of the material's: "Bra" isn't her braid
        self.assertEqual(self.run_js(["Hair_Braid", "Bra"], {"Bra": "bra"}, [["wear", "bare"], ["wear", "dressed"]]),
                         ["bare", "dressed"])
        self.assertEqual(self.run_js(["Hair_Braid"], {"Bra": "bra"}, [["wear", "bare"]]), ["dressed"])

    def test_whole_outfits(self):
        # a nightgown in the same model: her everyday clothes or it, never both; underwear goes with either
        mats = ["N00_010_01_Onepiece_00_CLOTH_01 (Instance)", "N00_010_01_Onepiece_00_CLOTH_02 (Instance)",
                "N00_090_00_Underwear_Bra_CLOTH", "N00_090_00_Underwear_Panties_CLOTH", "Nightgown"]
        names = {"CLOTH_01": "top", "CLOTH_02": "bottoms", "Underwear_Bra": "bra", "Underwear_Panties": "panties",
                 "Nightgown": "nightgown"}
        extra = {"outfits": {"nightgown": {"pieces": ["nightgown"], "tame": False}}}
        steps = [["wearOutfit", "nightgown"], ["set", "top", True], ["wear", "underwear"], ["wear", "dressed"],
                 ["wearOutfit", "pyjamas"], ["wear", "bare"], ["wearOutfit", "clothes"]]
        self.assertEqual(self.run_js(mats, names, steps, extra, shown=True), [
            ["top", "bottoms"],                                   # starts in her everyday clothes
            ["bra", "panties", "nightgown"],                      # changed: the sheer gown shows them
            ["bra", "panties", "nightgown"],                      # her top doesn't go on over it
            ["bra", "panties"],
            ["bra", "panties", "nightgown"],                      # dressed is dressed in the nightgown
            ["bra", "panties", "nightgown"],                      # no such outfit: nothing changes
            [],
            ["top", "bottoms"]])                                  # back into her clothes, dressed
        self.assertEqual(self.run_js(mats, names, steps, extra),
                         ["dressed", "dressed", "underwear", "dressed", "dressed", "bare", "dressed"])
        # her free time's look: the nightgown with nothing under it, in one change
        self.assertEqual(self.run_js(mats, names, [["wearOutfit", "nightgown", {"off": ["bra", "panties"]}],
                                                   ["wearOutfit", "clothes"]], extra, shown=True)[1:],
                         [["nightgown"], ["top", "bottoms"]])
        # a default_outfit name the harness couldn't send back ("Day Clothes") is "clothes"
        self.assertEqual(self.run_js(mats, names, [["wearOutfit", "nightgown"], ["wearOutfit", "clothes"]],
                                     dict(extra, default_outfit="Day Clothes"), shown=True)[-1], ["top", "bottoms"])
        # an outfit the model has no pieces for isn't offered; without the file's outfits, only the everyday one
        self.assertEqual(self.run_js(mats[:4], {k: v for k, v in names.items() if k != "Nightgown"},
                                     [["wearOutfit", "nightgown"]], extra), ["dressed"])


if __name__ == "__main__":
    unittest.main()


class Outfits(unittest.TestCase):
    """Whole outfits (outfits.json "outfits"): the page reports which she's in,
    her situation line names it, and the record keeps it."""

    def setUp(self):
        reset()
        self.open = mock.patch("web.livefeed.watching", return_value=True)
        self.open.start()

    def tearDown(self):
        self.open.stop()
        reset()

    def test_situation_line_names_the_outfit(self):
        clothes.note("dressed", [], ["nightgown", "bra", "panties"], outfit="nightgown",
                     outfits=["clothes", "nightgown"], not_tame=["nightgown"])
        with mock.patch.object(clothes, "_tame", return_value=False):
            self.assertEqual(clothes.describe(), "Wearing: your nightgown")
            clothes.note("underwear", ["nightgown"], ["nightgown", "bra", "panties"], outfit="nightgown",
                         outfits=["clothes", "nightgown"], not_tame=["nightgown"])
            self.assertEqual(clothes.describe(), "Wearing: just your underwear, your nightgown is off")
            clothes.note("dressed", [], ["top", "bra"], outfit="clothes", outfits=["clothes", "nightgown"])
            self.assertEqual(clothes.describe(), "")                       # everyday clothes: nothing to say
            clothes.note("underwear", ["top"], ["top", "bra"], outfit="clothes", outfits=["clothes", "nightgown"])
            self.assertEqual(clothes.describe(), "Wearing: just your underwear, your clothes are off")
        self.assertEqual(clothes.current()["not_tame"], [])

    def test_an_older_page_leaves_it_as_it_was(self):
        clothes.note("dressed", [], ["nightgown"], outfit="nightgown", outfits=["clothes", "nightgown"])
        clothes.note("dressed", [], ["nightgown"])
        self.assertEqual(clothes.current()["outfit"], "nightgown")

    def test_wear_outfit_tells_the_page(self):
        sent = []
        with mock.patch("web.livefeed.emit", lambda kind, **kw: sent.append((kind, kw))):
            clothes.wear_outfit("nightgown")
        self.assertEqual(sent, [("outfit", {"outfit": "nightgown", "show": True})])


class Saved(unittest.TestCase):
    """The outfit is kept per model in agent/outfit.json, so every page shows the same state."""

    def test_saved_per_model_and_restored(self):
        import tempfile
        import config
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "agent"))
            os.makedirs(os.path.join(d, "portrait", "models", "x"))
            open(os.path.join(d, "portrait", "models", "x", "x.vrm"), "w").close()
            with mock.patch.object(config, "BASE_DIR", d), mock.patch("web.livefeed.watching", return_value=True), \
                    mock.patch.object(config, "PORTRAIT_MODEL", "models/x/x.vrm", create=True):
                self.assertTrue(clothes.note("underwear", ["top", "bottoms"], ["top", "bottoms", "bra"],
                                             "mint", ["mint"], model="models/x/x.vrm"))
                self.assertEqual(clothes.saved("models/x/x.vrm"),
                                 {"wearing": "underwear", "off": ["top", "bottoms"], "pieces": ["top", "bottoms", "bra"],
                                  "set": "mint", "sets": ["mint"], "outfit": "", "outfits": [], "not_tame": [],
                                  "outfit_pieces": {}})
                many = [f"piece {i}" for i in range(10)]
                clothes.note("partly", many, many + ["bra"], model="models/x/x.vrm")
                self.assertEqual(clothes.saved("models/x/x.vrm")["off"], many)   # all of them, not the prompt's 8
                self.assertEqual(len(clothes.current()["off"]), 8)
                clothes.note("underwear", ["top", "bottoms"], ["top", "bottoms", "bra"], "mint", ["mint"],
                             model="models/x/x.vrm")
                self.assertFalse(clothes._model_ok("models/x/../../agent/outfit.json"))
                self.assertIsNone(clothes.saved("models/y/y.vrm"))
                clothes.note("dressed", [], model="../../etc/passwd")      # not a model: not kept
                self.assertEqual(clothes.saved("models/x/x.vrm")["wearing"], "underwear")
                reset()
                clothes.restore()
                now = clothes.current()
                self.assertEqual((now["wearing"], now["set"], now["pieces"]), ("underwear", "mint", ["top", "bottoms", "bra"]))
        reset()
        clothes._state.update(set="", sets=[])
