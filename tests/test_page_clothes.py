"""change_outfit and the portrait page together: her call (tools/wardrobe.py), the
page's own code dressing her (page_clothes.mjs, run through node on Sora's
parts), and what it reports read back by life/clothes.py. And that nothing
said, by the user or by her, changes her clothes without a call."""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests.offline  # noqa: F401,E402

from core import turnctx  # noqa: E402
from life import clothes  # noqa: E402
from tools import wardrobe  # noqa: E402
from web import livefeed  # noqa: E402

MODEL = os.path.join(ROOT, "portrait", "models", "sora", "sora")


def parts(vrm):
    """[(material, triangles)] of every part of a .vrm."""
    with open(vrm, "rb") as f:
        f.read(12)
        size, _ = struct.unpack("<II", f.read(8))
        j = json.loads(f.read(size))
    return [(j["materials"][p["material"]]["name"], j["accessors"][p["indices"]]["count"] // 3)
            for m in j["meshes"] for p in m["primitives"]]


def on_the_page(*cases):
    with open(MODEL + ".outfits.json", encoding="utf-8") as f:
        data = {"parts": parts(MODEL + ".vrm"), "outfits": json.load(f), "cases": cases}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(data, f)
    try:
        out = subprocess.run(["node", os.path.join(ROOT, "tests", "page_clothes.mjs"),
                              os.path.join(ROOT, "portrait", "viewer"), f.name], capture_output=True, text=True, timeout=120)
    finally:
        os.unlink(f.name)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node") and os.path.isfile(MODEL + ".vrm"), "needs node and Sora's model")
class HerCallOnThePage(unittest.TestCase):
    def setUp(self):
        self.sent = []
        for p in (mock.patch.dict(clothes._state), mock.patch.dict(clothes._wanted), mock.patch.dict(clothes._going, look={}),
                  mock.patch.object(clothes, "_tame", lambda: False), mock.patch.object(clothes, "_model_ok", lambda m: False),
                  mock.patch.object(livefeed, "portrait_open", lambda: True),
                  mock.patch.object(livefeed, "emit", lambda kind, **d: self.sent.append(dict(d, t=kind)))):
            p.start()
            self.addCleanup(p.stop)

    def calls(self, *calls, by=lambda *a: wardrobe._change_outfit(*a)):
        """Each call on what the page last reported: [(what the tool said, the page's step)], the start first."""
        events, steps = [], on_the_page({"events": []})[0]
        said = [""]
        for args in calls:
            clothes._going["look"] = {}
            clothes.report(steps[-1]["reports"][-1][1])
            self.sent.clear()
            said.append(by(*args))
            self.assertEqual(len(self.sent), 1, args)
            events += self.sent
            steps = on_the_page({"events": events})[0]
        return list(zip(said, steps))

    def test_an_evening_of_calls(self):
        # his requests of 2026-12-25, as calls
        with turnctx.begin(said="put on your cherry panties and the nightgown"):      # a colour he asked for: on that piece
            got = self.calls(("nightgown",), ("ocean",), ("", "nightgown"), ("", "bra, panties"), ("ocean bra",),
                             ("cherry panties, nightgown",), ("", "everything"), ("bra",), ("dressed",))
        looks = [(s["look"]["outfit"], s["look"]["set"], s["look"]["colours"], s["look"]["off"]) for _, s in got]
        self.assertEqual(looks, [
            ("clothes", "white", {}, []),
            ("nightgown", "white", {}, []),
            ("nightgown", "ocean", {}, []),
            ("nightgown", "ocean", {}, ["nightgown"]),
            ("nightgown", "ocean", {}, ["bra", "nightgown", "panties"]),
            ("nightgown", "ocean", {}, ["nightgown", "panties"]),
            ("nightgown", "ocean", {"panties": "cherry"}, []),
            ("nightgown", "ocean", {"panties": "cherry"}, ["bra", "nightgown", "panties"]),
            ("nightgown", "ocean", {"panties": "cherry"}, ["nightgown", "panties"]),
            ("clothes", "ocean", {"panties": "cherry"}, []),
        ])
        # what the tool told her is what the page ended up with, and the server knows it's done
        self.assertTrue(clothes._going["look"])
        clothes.report(got[-1][1]["reports"][-1][1])
        self.assertEqual(clothes._going["look"], {})
        for said, step in got[1:]:
            clothes.report(step["reports"][-1][1])
            self.assertIn(wardrobe._Look(clothes.known()).says(), said)
        # each piece comes off with its own gesture
        self.assertEqual(got[4][1]["played"], ["bra_off", "panties_off"])

    def test_a_day_of_its_own_picks(self):
        # free time (mind/freetime.py): what it says it wants on is what the page ends up in
        got = self.calls(("nightie, cherry",), ("ocean nightgown with nothing under it",), ("white bra, ocean panties",),
                         ("cherry nightgown, white bra, mint panties",), ("nothing at all",), ("my clothes",), ("just my underwear, ocean",),
                         by=wardrobe.pick)
        looks = [(s["look"]["outfit"], s["look"]["set"], s["look"]["colours"], s["look"]["off"]) for _, s in got[1:]]
        self.assertEqual(looks, [
            ("nightgown", "cherry", {}, []),
            ("nightgown", "ocean", {}, ["bra", "panties"]),
            ("nightgown", "white", {}, ["nightgown"]),                          # always one set: the first it named
            ("nightgown", "cherry", {}, []),
            ("nightgown", "cherry", {}, ["bra", "nightgown", "panties"]),
            ("clothes", "cherry", {}, []),
            ("clothes", "ocean", {}, ["top"]),
        ])
        for (said, changed), step in got[1:]:
            clothes._going["look"] = {}
            clothes.report(step["reports"][-1][1])
            self.assertEqual((wardrobe.wearing(wardrobe._Look(clothes.known())), changed), (said, True))

    def test_words_alone_change_nothing(self):
        # she answered "I'm not feeling it right now" to the first, and it came off anyway (2026-11-28);
        # the last reply had her undress by what she said, not did (2026-12-25)
        his = ["take  off your shirt", "please put on your nightgown", "take off your bra and panties", "please get dressed"]
        hers = ["*crosses arms over my chest* I'm not feeling it right now.", "*I slip out of my dress and into the nightgown*",
                "*unhooks my bra*", '"...not just treating me like something to dress or undress..." *A smirk.*']
        steps, = on_the_page({"events": [dict(t="turn", text=x, source="typed", at=5) for x in his]
                              + [dict(t="tok", p="a", s=x) for x in hers]})
        for step in steps[1:]:
            self.assertEqual(step["look"], steps[0]["look"])

    def test_tame_mode(self):
        look = dict(t="outfit", look=True, outfit="nightgown", set="ocean", colours={}, off=[], show=True)
        steps, = on_the_page({"tame": True, "events": [look, dict(look, outfit="clothes", off=["bra"])]})
        self.assertEqual([s["look"] for s in steps], [steps[0]["look"]] * 3)


if __name__ == "__main__":
    unittest.main()
