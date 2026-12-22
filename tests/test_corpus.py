"""A corpus (docs/corpus.md): any text to keep training the model on.
training/export.py reads the folder; training/train.py packs it into blocks."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from tests.offline import FAKE  # noqa: E402,F401

from training import dataset, export  # noqa: E402


def write(path, data, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        f.write(data)


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for p in (mock.patch.object(dataset, "FOLDER", self.tmp),
                  mock.patch.object(export, "CORPUS", os.path.join(self.tmp, "corpus"))):
            p.start()
            self.addCleanup(p.stop)
        self.src = os.path.join(self.tmp, "corpus", "mine")

    def run_export(self):
        return export.export_corpus("mine", os.path.join(self.tmp, "export"))

    def rows(self, path):
        with open(path) as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_code_and_prose_go_in_whole(self):
        code = "def jump(player):\n    if player.grounded:\n        player.vy = -12\n"
        write(os.path.join(self.src, "game", "jump.py"), code)
        write(os.path.join(self.src, "notes.md"), "# Notes\n\nThe jump feels floaty.\n")
        used, n_train, n_test, chars, paths, skipped = self.run_export()
        rows = self.rows(paths["train"]) + self.rows(paths["test"])
        texts = {r["path"]: r["text"] for r in rows}
        self.assertEqual((used, skipped), (2, 0))
        self.assertEqual(texts[os.path.join("game", "jump.py")], os.path.join("game", "jump.py") + "\n\n" + code.strip("\n"))
        self.assertIn("        player.vy = -12", texts[os.path.join("game", "jump.py")])     # indentation kept
        self.assertEqual(texts["notes.md"], "# Notes\n\nThe jump feels floaty.")       # prose: no path line
        self.assertTrue(paths["train"].endswith("corpus-mine-train.jsonl"))
        self.assertEqual(n_train + n_test, 2)
        self.assertGreaterEqual(n_test, 1)                                              # something to measure on

    def test_what_is_left_out(self):
        write(os.path.join(self.src, "a.txt"), "the same text\n" * 50)
        write(os.path.join(self.src, "copy", "a.txt"), "the same text\n" * 50)        # once, not twice
        write(os.path.join(self.src, "blob.txt"), b"\x00\x01binary", "wb")             # binary
        write(os.path.join(self.src, "picture.png"), "not text")                       # not a text file
        write(os.path.join(self.src, "node_modules", "x.js"), "var x = 1;\n")          # a build folder
        write(os.path.join(self.src, ".git", "config"), "[core]\n")
        write(os.path.join(self.src, "package-lock.json"), '{"lockfileVersion": 3}\n')    # made by a tool
        write(os.path.join(self.src, "app.min.js"), "var a=1;var b=2;\n")
        used, n_train, n_test, _chars, _paths, skipped = self.run_export()
        self.assertEqual((used, skipped, n_train + n_test), (2, 1, 1))

    def test_big_files_are_cut_into_sections(self):
        write(os.path.join(self.src, "book.txt"), "\n\n".join(f"Paragraph {i}. " + "words " * 400 for i in range(200)))
        _used, n_train, n_test, chars, paths, _skipped = self.run_export()
        rows = self.rows(paths["train"]) + self.rows(paths["test"])
        self.assertGreater(len(rows), 10)
        self.assertTrue(all(len(r["text"]) <= export.SECTION for r in rows))
        self.assertTrue(all(r["text"].startswith("Paragraph") for r in rows))          # cut between paragraphs
        self.assertGreater(n_test, 0)

    def test_sections_keep_everything(self):
        code = "\n".join(f"    line {i}" for i in range(500))
        pieces = export.sections(code, size=1000)
        self.assertTrue(all(len(p) <= 1000 for p in pieces))
        self.assertEqual("\n".join(pieces), code.strip("\n"))                           # nothing lost or changed
        self.assertEqual(export.sections("x" * 2500, size=1000), ["x" * 1000, "x" * 1000, "x" * 500])

    def test_an_epub(self):
        from tests import test_epub
        os.makedirs(self.src, exist_ok=True)
        test_epub.make(os.path.join(self.src, "book.epub"),
                       [("c1.xhtml", f"<h1>One</h1><p>She walked into the garden at dusk. {test_epub.LONG}</p>")],
                       extra_files={"OEBPS/toc.ncx": test_epub.ncx([("One", "c1.xhtml")])})
        _used, _n, _t, _c, paths, skipped = self.run_export()
        text = " ".join(r["text"] for r in self.rows(paths["train"]) + self.rows(paths["test"]))
        self.assertEqual(skipped, 0)
        self.assertIn("She walked into the garden at dusk.", text)

    def test_no_files_or_a_bad_name(self):
        with self.assertRaises(ValueError):
            self.run_export()
        for bad in ("", "../x", "my code", "a/b"):
            with self.assertRaises(ValueError, msg=bad):
                export.corpus_folder(bad)

    def test_the_command(self):
        write(os.path.join(self.src, "a.md"), "Some notes about the house.\n")
        with mock.patch.object(export, "OUT", os.path.join(self.tmp, "export")), \
                mock.patch("sys.stdout") as out:
            self.assertEqual(export.main(["corpus", "mine"]), 0)
        self.assertIn("corpus mine: 1 files", "".join(c.args[0] for c in out.write.call_args_list))
        self.assertEqual(export.main(["corpus"]), 2)


class Packing(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, os.path.join(HERE, "training"))
        self.addCleanup(sys.path.remove, os.path.join(HERE, "training"))
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def blocks(self, docs, block, eos=None):
        import train

        path = os.path.join(self.tmp, "t.tokens")
        n = train.pack(iter(docs), path, eos)
        return train.Blocks(path, block), n

    @unittest.skipIf(__import__("importlib").util.find_spec("numpy") is None, "numpy isn't installed")
    def test_blocks_are_full_and_every_token_learned(self):
        blocks, n = self.blocks([[1, 2, 3], [4, 5], [6, 7, 8, 9]], block=4, eos=0)
        # 1 2 3 0 | 4 5 0 6 | 7 8 9 0
        self.assertEqual(n, 12)
        self.assertEqual([blocks[i]["input_ids"] for i in range(len(blocks))], [[1, 2, 3, 0], [4, 5, 0, 6], [7, 8, 9, 0]])
        with self.assertRaises(IndexError):
            blocks[3]

    @unittest.skipIf(__import__("importlib").util.find_spec("numpy") is None, "numpy isn't installed")
    def test_a_scrap_at_the_end_is_dropped(self):
        self.assertEqual(len(self.blocks([list(range(1, 18))], block=16)[0]), 1)     # 16 and a 1-token scrap
        blocks, _ = self.blocks([list(range(1, 25))], block=16)                         # 16 and 8: kept
        self.assertEqual([len(blocks[i]["input_ids"]) for i in range(len(blocks))], [16, 8])
        self.assertEqual(len(self.blocks([], block=16)[0]), 0)

    @unittest.skipIf(__import__("importlib").util.find_spec("torch") is None, "torch isn't installed")
    def test_a_short_block_learns_nothing_in_its_padding(self):
        import train

        batch = train.collate([{"input_ids": [5, 6, 7]}, {"input_ids": [8]}])
        self.assertEqual(batch["input_ids"].tolist(), [[5, 6, 7], [8, 0, 0]])
        self.assertEqual(batch["labels"].tolist(), [[5, 6, 7], [8, -100, -100]])
        self.assertEqual(batch["attention_mask"].tolist(), [[1, 1, 1], [1, 0, 0]])

    def test_read_texts(self):
        import train

        path = os.path.join(self.tmp, "t.jsonl")
        write(path, json.dumps({"text": "one", "path": "a"}) + "\n\n" + json.dumps({"text": "two"}) + "\n")
        self.assertEqual(list(train.read_texts(path)), ["one", "two"])
        self.assertEqual(list(train.read_texts(os.path.join(self.tmp, "none.jsonl"))), [])


class Script(unittest.TestCase):
    def test_it_parses_and_wants_a_name(self):
        sh = os.path.join(HERE, "training", "train.sh")
        subprocess.run(["bash", "-n", sh], check=True)
        done = subprocess.run(["bash", sh, "corpus"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("corpus <name>", done.stderr)
        done = subprocess.run(["bash", sh, "corpus", "../x"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
