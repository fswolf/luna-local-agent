"""What's on screen says "Luna", "the model" or "it", never "she": an avatar can be anyone, and
some have no pronouns at all (agent.json "pronouns"). Messages, commands, help, plugins, logs, pages
and start scripts are read here; code comments aren't. And the parts that match an avatar's own
words (*bites his lip*) go by its pronoun."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests.offline  # noqa: F401,E402

from life import gestures  # noqa: E402
from mind.mood import show, walkaway  # noqa: E402

SHE = re.compile(r"\b(?:she|hers?|herself)\b", re.I)
SKIP = ("tests", "lab", "docs", "node_modules", "models", "knowledge", "backup", "venv", "__pycache__")
# Words that are matched, never shown: stop lists, pronoun tables, what a reply or a message may say
MATCHED = {
    "config/base.py", "core/firstrun.py", "core/specifics.py", "core/transcript.py", "life/clothes_words.py",
    "llm/claims.py", "llm/second_look.py", "mind/factstore.py", "mind/forgetting.py", "mind/longterm.py",
    "mind/mood/appraise.py", "mind/notebook.py", "mind/pages.py", "mind/skills.py", "mind/thoughtlog.py",
    "tools/manual.py", "web/connect.py", "tests/test_screen_words.py"}
MATCHED_LINES = {("life/gestures.py", "a an and the you"), ("life/gestures.py", '"she", "her", "her"'),
                 ("life/gestures.py", r"\bher"), ("tools/memory.py", "say about her trip?")}
PAGE_CODE = re.compile(r"\.her\b|--her\b|\bmsg her|'her(?: wait)?'|\bher (?:=|\|\||&&)|&& her\b|!her\b|\(her &&|\bher\.|\(\?:her\||she/her|HERS|\bhers\b[ ,]*(?:=|&&)|\$\{them\}"
                       r"|_about\"")


def files(*ends):
    for folder, inside, names in os.walk(ROOT):
        inside[:] = [d for d in inside if d not in SKIP and not d.startswith(".")]
        for n in names:
            if n.endswith(ends):
                yield os.path.relpath(os.path.join(folder, n), ROOT).replace(os.sep, "/")


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8", errors="replace") as f:
        return f.read()


def shown_in_python(path):
    """(line, words) for every string in a file that isn't a docstring or part of a page's own code."""
    try:
        tree = ast.parse(read(path))
    except SyntaxError:
        return
    docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            for i, line in enumerate(re.sub(r"/\*.*?\*/|<!--.*?-->", "", n.value, flags=re.S).split("\n")):
                line = re.sub(r"(?:^|\s)(?://|--) .*$", "", line)
                if SHE.search(line):
                    yield n.lineno + i, line.strip()


def shown_on_a_page(path):
    text = re.sub(r"/\*.*?\*/|<!--.*?-->", lambda m: "\n" * m.group().count("\n"), read(path), flags=re.S)
    mark = r"(?:^|[\s;{}(),])//.*$" if path.endswith((".js", ".html")) else r"(?:^|\s)#.*$"
    for i, line in enumerate(text.split("\n"), 1):
        line = re.sub(mark, "", line)
        if SHE.search(line) and not PAGE_CODE.search(line):
            yield i, line.strip()


class NeverShe(unittest.TestCase):
    def test_messages_commands_plugins_and_logs(self):
        found = [f"{p}:{i}: {words[:120]}" for p in files(".py") if p not in MATCHED for i, words in shown_in_python(p)
                 if not any(p == f and part in words for f, part in MATCHED_LINES)
                 and words.lower() not in ("she", "her")]
        self.assertEqual(found, [])

    def test_pages_and_scripts(self):
        # (gesture files are written with "her", and read in the avatar's own pronouns: below)
        found = [f"{p}:{i}: {words[:120]}" for p in files(".js", ".html", ".sh", ".ps1", ".command")
                 if not p.startswith("portrait/gestures/") for i, words in shown_on_a_page(p)]
        self.assertEqual(found, [])


class ItsOwnWords(unittest.TestCase):
    def test_a_gesture_file_is_read_in_its_pronouns(self):
        about = "leans back, a hand on her hip, touches herself: hair in front of her, eyes on you"
        self.assertEqual(gestures._own(about), about)
        for three, want in ((("he", "him", "his"), "leans back, a hand on his hip, touches himself: hair in front of him, eyes on you"),
                            (("they", "them", "their"), "leans back, a hand on their hip, touches themselves: hair in front of them, eyes on you"),
                            (("it", "it", "its"), "leans back, a hand on its hip, touches itself: hair in front of it, eyes on you")):
            with mock.patch("config.AGENT_PRONOUNS", three):
                self.assertEqual(gestures._own(about), want)
        for path in files(".js"):               # a "she" has no place there: "they bites" doesn't read
            if path.startswith("portrait/gestures/"):
                m = re.search(r"""^\s*about:\s*(["'])(.*?)\1""", read(path), re.M)
                self.assertNotRegex(m.group(2) if m else "", r"(?i)\b(she|hers|him|his|he)\b", path)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_what_it_writes_sets_a_gesture_off(self):
        page = r"""
const fs = require('fs'), [root, job] = [process.argv[1], JSON.parse(process.argv[2])], out = {};
const src = fs.readFileSync(root + '/portrait.js', 'utf8'), face = fs.readFileSync(root + '/face.js', 'utf8');
const cut = (s, from, to) => { const i = s.indexOf(from), j = s.indexOf(to, i); if (i < 0 || j < 0) throw new Error('moved: ' + from); return s.slice(i, j); };
for (const [who, pronouns, lines] of job) {
  const acts = new Function('cfg', 'GESTURE_KEYWORDS', 'let ACTS = [];' + cut(src, 'function buildActs()', '// The gesture for one action') + 'buildActs(); return ACTS;')(
    { pronouns }, { lip: ['bites her lip'], rub: ['rubs herself'], arms: ['flexes his arms'] });
  const faces = new Function('cfg', cut(face, 'const OWN = ', '// A mood\'s own resting shapes') + 'return KEYWORDS;')({ pronouns });
  out[who] = lines.map(l => [acts.find(a => [...l.matchAll(a.words)].length)?.name || '', faces.find(([re]) => re.test(l))?.[1] || '']);
}
console.log(JSON.stringify(out));"""
        job = [["unset", [], ["bites her lip", "bites his lip", "rubs herself", "bite my lip", "tilts her head"]],
               ["he", ["he", "him", "his"], ["bites his lip", "bites her lip", "rubs himself", "rub myself", "tilts his head", "flexes his arms"]],
               ["they", ["they", "them", "their"], ["bites their lip", "rubs themself", "rubs themselves", "shakes their head"]],
               ["it", ["it", "it", "its"], ["bites its lip", "rubs itself", "tilts its head"]]]
        done = subprocess.run(["node", "-e", page, os.path.join(ROOT, "portrait", "viewer"), json.dumps(job)],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {
            "unset": [["lip", "bite"], ["", ""], ["rub", ""], ["lip", "bite"], ["", "thinking"]],
            "he": [["lip", "bite"], ["", ""], ["rub", ""], ["rub", ""], ["", "thinking"], ["arms", ""]],
            "they": [["lip", "bite"], ["rub", ""], ["rub", ""], ["", "no"]],
            "it": [["lip", "bite"], ["rub", ""], ["", "thinking"]]})

    def test_moods_name_who_they_are_with(self):
        with mock.patch("config.USER", "Sam"):
            self.assertEqual(show._phrase("furious", ["furious with {user}"]), "furious with Sam")
            self.assertEqual(show._phrase("own", ["cross with him"]), "cross with him")      # yours: as you wrote it
            with mock.patch.object(walkaway, "_walk", lambda: {"lines": ["Goodnight, {user}."]}), mock.patch.dict(walkaway.S.away_state, said=False):
                self.assertEqual(walkaway.leaving_line(), "Goodnight, Sam.")
        self.assertNotRegex(json.dumps([v.get("lines") for v in json.loads(read("agent/moods.json")).get("states", {}).values()]),
                            r"\b(him|his|he|her|she)\b")


if __name__ == "__main__":
    unittest.main()
