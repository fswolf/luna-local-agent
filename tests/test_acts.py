"""The *actions* in a reply: life/gestures.py actions() on the server and
portrait/viewer/acts.js on the page read them the same, never take what's said
for one, and what they set off on the page (portrait.js actOut, run through node
with the real gesture files)."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests.offline  # noqa: F401,E402

from life import gestures  # noqa: E402
from llm import second_look, streaming  # noqa: E402
from web import livefeed  # noqa: E402
from web.portrait_serve import PortraitCut  # noqa: E402

LONG = "leans in close and stays there, " * 8 + "quiet"        # past the old limits: 80, 120 and 160
CASES = {
    "*waves* hi": ["waves"], "*hugs you": [], "a *b* c *d* e": ["b", "d"],
    f'*{LONG}* "I could hug you, or wave" *smiles*': [LONG, "smiles"],
    "~gasp* Hello, my love! It *is* fancy *nods*": ["is", "nods"],
    "**waves** and **bold** *winks*": ["winks"],
    "*opens and never closes\n*waves* there": ["waves"],
    "* a list item\n* another\n*waves*": ["waves"],
    "```\nx = a *b* c\n```\n*waves*": ["waves"], "so: ```a *b*\n*c*\n``` *waves*": ["waves"], "2*3*4 = 24": [],
}
PAGE = r"""
const V = process.argv[1], fs = require('fs'), job = JSON.parse(process.argv[2]);
(async () => {
  const { createActs } = await import('file://' + V + '/viewer/acts.js');
  const pieces = (t, n) => t.match(new RegExp(`[^]{1,${n}}`, 'gu')) || [];
  const read = {};
  for (const t of job.cases) read[t] = [1, 4, 1000].map(n => { const a = createActs(); return pieces(t, n).flatMap(p => a.feed(p)); });
  const KW = {}, GESTURES = {};
  for (const f of fs.readdirSync(V + '/gestures')) if (f.endsWith('.js') && !f.startsWith('_')) {
    const g = GESTURES[f.slice(0, -3)] = (await import('file://' + V + '/gestures/' + f)).default;
    if (g.keywords?.length) KW[f.slice(0, -3)] = g.keywords;
  }
  const src = fs.readFileSync(V + '/viewer/portrait.js', 'utf8');
  const cut = (from, to) => { const i = src.indexOf(from), j = src.indexOf(to, i); if (i < 0 || j < 0) throw new Error('portrait.js moved: ' + from); return src.slice(i, j); };
  const played = {};
  for (const [name, events] of Object.entries(job.plays)) {
    const out = [], env = { GESTURE_KEYWORDS: KW, cfg: {}, createActs, GESTURES, lengthOf: () => 2, lewdBlocked: n => !!GESTURES[n]?.lewd, out,
      gmode: { mode: 'keywords' }, OPENED: 0, twitch() {}, turnFromYou: () => false, fromYou() {}, mind: {} };
    const handle = new Function(...Object.keys(env), 'let waveBack = false; const gesture = n => { out.push(n); return true; }, withHands = gesture;'
      + cut('const said = {', 'const OPENED') + cut('let ACTS = [];', '// On her own: every so often while idle')
      + 'buildActs(); return ev => { switch (ev.t) {' + cut("    case 'turn':", "    case 'outfit':") + '} };')(...Object.values(env));
    for (const ev of events) for (const s of ev.t === 'tok' ? pieces(ev.s, 5) : [ev.s]) handle({ ...ev, s });
    played[name] = out;
  }
  console.log(JSON.stringify({ read, played }));
})().catch(e => { console.error(e); process.exit(1); });
"""


def tok(s, **more):
    return dict(t="tok", p="a", s=s, **more)


PLAYS = {
    # what's said between two actions, and code, set nothing off ("JUMP", #1969; "stretching" in speech, #1737)
    "speech": ([tok(f'*{LONG}* "I could hug you, or wave, or jump" *is* ```\nJUMP *jump*\n```')], []),
    "a long one": ([tok(f"*{LONG}, then hugs you*")], ["hug"]),
    "one an action": ([tok("*waves and hugs you* Hi. *jumps*")], ["wave", "jump"]),
    "emoji": ([tok("hey 👋")], ["wave"]),
    "a draft": ([tok("*waves*", draft=True)], []),
    "the second look's answer": ([tok("*waves*", draft=True), dict(t="said", s="Oh! *hugs you*")], ["hug"]),
    "each turn afresh": ([tok("*waves*"), dict(t="turn", source="typed", text=""), tok("*waves*")], ["wave", "wave"]),
}


class Reading(unittest.TestCase):
    def test_on_the_server(self):
        for text, want in CASES.items():
            self.assertEqual(gestures.actions(text), want, text)
        self.assertEqual(gestures.actions("(waves) and (hugs *you*)"), ["waves", "you"])

    @unittest.skipUnless(shutil.which("node"), "node isn't installed")
    def test_on_the_page(self):
        ran = subprocess.run(["node", "-e", PAGE, os.path.join(ROOT, "portrait"), json.dumps(
            {"cases": list(CASES), "plays": {k: v[0] for k, v in PLAYS.items()}})], capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr[-2000:])
        got = json.loads(ran.stdout)
        for text, want in CASES.items():
            self.assertEqual(got["read"][text], [want] * 3, text)          # whatever the size of a piece
        for name, (_events, want) in PLAYS.items():
            self.assertEqual(got["played"][name], want, name)


class Drafts(unittest.TestCase):
    def test_marked_and_kept_from_the_station(self):
        sent = []
        with mock.patch.object(streaming, "_stream_deltas", lambda p: iter([{"content": "*waves*"}])), \
                mock.patch.object(livefeed, "watching", lambda: True), \
                mock.patch.object(livefeed, "emit", lambda t, **d: sent.append(dict(d, t=t))), \
                mock.patch.object(gestures, "from_tags") as played:
            streaming._streamed_message({}, streaming._Narrator())
            played.assert_not_called()
            streaming._streamed_message({}, streaming._Narrator(lambda s: None))
            played.assert_called()
        toks = [e for e in sent if e["t"] == "tok"]
        self.assertEqual([bool(e.get("draft")) for e in toks], [True, False])
        self.assertEqual([PortraitCut()(e) is None for e in toks], [True, False])

    def test_the_answer_taken_over_plays_with_the_voice_on_or_off(self):
        for voice in (None, lambda s: None):
            with mock.patch.object(gestures, "from_tags") as played, mock.patch.object(livefeed, "emit") as emit:
                second_look._say_correction("Oh! *hugs you*", voice, True)
            self.assertIn("*hugs you*", played.call_args.args[0])
            emit.assert_called_once_with("said", s="Oh! *hugs you*")


if __name__ == "__main__":
    unittest.main()
