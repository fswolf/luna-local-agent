"""Approved examples -> the trainer's files (docs/patches.md).

    python3 -m training.export gesture      (or habit)
    python3 -m training.export style [name] (text from agent/dataset/style/[name]/)
    python3 -m training.export corpus <name> (any text from agent/dataset/corpus/<name>/)

Writes agent/dataset/export/<kind>-train.jsonl and <kind>-test.jsonl, one
conversation per line: {"messages": [system, ..., user, assistant], "label":
true}, the last message being her reply. "label" says which way: true is a
reply to give (your thumbs up, your version, her rewrite from your note),
false one not to give (a thumbs down left at that, and the reply you
corrected, beside your version of it). Plain training (SFT) learns only the
true ones; KTO learns from both (training/train.py). A dropped example (the
examples page's Drop) is neither: it's left out.

A tool turn has its calls between your message and her answer, the way
the server sent them to her: an assistant message with tool_calls, a tool
message per result. A line carries "tools", the definitions she was offered
(on a turn that called nothing too, when it was kept with them), so the chat
template writes them into her prompt as it did then.

About one in ten is held back as the test set and never trained on. Which
ones is fixed by each example's id, so an example stays on the same side
every time you export, however many more you collect.
"""
import hashlib
import json
import os
import re
import sys

from training import dataset

OUT = os.path.join(dataset.FOLDER, "export")
TEST_SHARE = 10          # one in ten held back
ENOUGH = 300             # a first patch wants 300 to 500


def held_back(example_id):
    return int(hashlib.sha1(str(example_id).encode()).hexdigest(), 16) % TEST_SHARE == 0


def _arguments(raw):
    """A call's arguments as an object: chat templates differ on strings,
    and Qwen's XML form walks them key by key."""
    if isinstance(raw, dict):
        return raw
    try:
        out = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return out if isinstance(out, dict) else {}


def _steps(rounds):
    """A tool turn's rounds as chat messages, or None if they don't pair up."""
    out, open_ids = [], []          # the calls still waiting for their result, in order
    for m in rounds or ():
        if m.get("role") == "assistant" and m.get("tool_calls"):
            calls = []
            for i, c in enumerate(m["tool_calls"]):
                f = c.get("function") or {}
                if not f.get("name"):
                    return None
                calls.append({"id": c.get("id") or f"call_{len(out)}_{i}", "type": "function",
                              "function": {"name": f["name"], "arguments": _arguments(f.get("arguments"))}})
            out.append({"role": "assistant", "content": str(m.get("content") or ""), "tool_calls": calls})
            open_ids = [c["id"] for c in calls]
        elif m.get("role") == "tool" and open_ids:
            given = m.get("tool_call_id")
            tid = given if given in open_ids else open_ids[0]
            open_ids.remove(tid)
            out.append({"role": "tool", "tool_call_id": tid,
                        "name": str(m.get("name") or ""), "content": str(m.get("content") or "")})
        else:
            return None
    return out if out and out[-1]["role"] == "tool" and not open_ids else None


def conversation(example):
    """The chat she answered, with the reply she should have given last
    (and a tool turn's calls and results before it)."""
    msgs = [{"role": m["role"], "content": m["content"]} for m in example.get("messages") or []
            if m.get("role") in ("system", "user", "assistant") and isinstance(m.get("content"), str)]
    if not msgs or msgs[-1]["role"] != "user" or not str(example.get("reply") or "").strip():
        return None
    out = {}
    if example.get("rounds"):
        steps = _steps(example["rounds"])
        if steps is None:
            return None
        msgs += steps
    if example.get("tools"):
        out["tools"] = example["tools"]
    out["messages"] = msgs + [{"role": "assistant", "content": example["reply"].strip()}]
    return out


def _bad(example):
    """A thumbs down left at that (or marked bad on the examples page): a reply
    not to give. A dropped one is approved False too, but it means "leave it
    out", not "she shouldn't" (training/dataset.py is_bad)."""
    return dataset.is_bad(example)


def labelled(example):
    """The example's lines for the trainer, each {"messages", ["tools"], "label"}:
    a good one (label true); a corrected one also gives what she said, as a
    reply not to give (label false); a thumbs down alone, one not to give."""
    out = []
    if example.get("approved") is True:
        conv = conversation(example)
        if conv:
            out.append(dict(conv, label=True))
            original = str(example.get("original") or "").strip()
            if original and original != str(example.get("reply") or "").strip():
                was = dict(example, reply=original)
                if "original_rounds" in example:
                    # a sent-back turn: what she said first, after only the calls she'd made by then
                    was["rounds"] = example.get("original_rounds") or []
                bad = conversation(was)
                if bad:
                    out.append(dict(bad, label=False))
    elif _bad(example):
        conv = conversation(example)
        if conv:
            out.append(dict(conv, label=False))
    return out


def export(kind, folder=OUT):
    """(train count, test count, paths). ValueError for an unknown kind."""
    if kind not in dataset.KINDS:
        raise ValueError(f"no such kind {kind!r} - {', '.join(dataset.KINDS)}")
    train, test = [], []
    for ex in dataset.examples(kind):
        # a pair (your version and what she said) stays on one side together
        (test if held_back(ex.get("id")) else train).extend(labelled(ex))
    os.makedirs(folder, exist_ok=True)
    paths = {}
    for name, rows in (("train", train), ("test", test)):
        paths[name] = os.path.join(folder, f"{kind}-{name}.jsonl")
        with open(paths[name], "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(train), len(test), paths


# --- style: a writing style, from text ------------------------------------
# A style patch learns how a pile of writing reads (novels, a genre, an
# author she should sound like), not facts from it: a small model trained
# on physics books learns to sound like physics, and makes up the rest.
# The text is cut into pieces of about CHUNK characters at paragraph breaks,
# and every word is learned. Your approved chat examples go in with it, so
# she keeps answering you instead of narrating; without any, a style patch
# can turn every reply into a page of a book.
STYLE = os.path.join(dataset.FOLDER, "style")
CHUNK = 6000             # characters, about 1500 tokens
SHORTEST = 400           # a piece shorter than this (a heading, a copyright line) is left out
TEXT_FILES = (".txt", ".md")


def style_folder(name=""):
    """agent/dataset/style/<name>/. The name goes into the patch's file name,
    and her server reads its list of patches split on spaces: letters,
    numbers, - and _ only."""
    name = str(name or "").strip()
    if name and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", name):
        raise ValueError(f"{name!r}: a style's folder name is letters, numbers, - and _ (novels, dark-romance)")
    return os.path.join(STYLE, name) if name else STYLE


def chunks(text, size=CHUNK):
    """The text in pieces of about size characters, cut between paragraphs
    (or, inside a paragraph longer than that, between sentences)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Paragraphs are blank-line apart in most books (the lines inside one are
    # just wrapped); a file without a single blank line has one per line,
    # and joining those would lose every paragraph break the style has.
    blocks = re.split(r"\n[ \t]*\n", text) if re.search(r"\n[ \t]*\n", text) else text.split("\n")
    paras = [" ".join(p.split()) for p in blocks]
    out, cur = [], ""
    for para in (p for p in paras if p):
        pieces = [para]
        if len(para) > size:            # one huge paragraph: by sentences
            pieces, part = [], ""
            sents = para.replace(". ", ".\x00").split("\x00")
            # no sentence ends at all (a wall of text): cut it at the size
            sents = [x[i:i + size] for x in sents for i in range(0, len(x), size)]
            for sent in sents:
                if part and len(part) + len(sent) + 1 > size:
                    pieces.append(part)
                    part = ""
                part = f"{part} {sent}".strip()
            if part:
                pieces.append(part)
        for piece in pieces:
            if cur and len(cur) + len(piece) + 2 > size:
                out.append(cur)
                cur = ""
            cur = f"{cur}\n\n{piece}" if cur else piece
    if cur:
        out.append(cur)
    return [c for c in out if len(c) >= SHORTEST]


def export_style(name="", folder=OUT):
    """(text pieces, chat examples mixed in, test count, paths) for a style
    patch. ValueError when there's no text."""
    src = style_folder(name)
    files = sorted(os.path.join(dp, f) for dp, _dirs, fs in os.walk(src) for f in fs
                   if f.lower().endswith(TEXT_FILES)) if os.path.isdir(src) else []
    if not files:
        raise ValueError(f"no text to learn a style from: put .txt files in {src}")
    train, test = [], []
    for path in files:
        with open(path, encoding="utf-8", errors="replace") as f:
            for piece in chunks(f.read()):
                key = hashlib.sha1(piece.encode()).hexdigest()
                (test if held_back(key) else train).append({"text": piece})
    if not train:
        raise ValueError(f"the text in {src} is too short to learn from")
    pieces = len(train)
    chat = 0
    for kind in dataset.KINDS:
        for ex in dataset.examples(kind):
            conv = conversation(ex) if ex.get("approved") is True and not held_back(ex.get("id")) else None
            if conv:
                train.append(dict(conv, label=True))
                chat += 1
    os.makedirs(folder, exist_ok=True)
    tag = "style" + (f"-{name}" if name else "")
    paths = {}
    for which, rows in (("train", train), ("test", test)):
        paths[which] = os.path.join(folder, f"{tag}-{which}.jsonl")
        with open(paths[which], "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return pieces, chat, len(test), paths


# --- corpus: raw text to keep training the model on -------------------------
# Anything you choose (code, docs, novels, notes), learned word for word, with
# no chat around it: continued training, to make the model know the material
# rather than pick up a habit (docs/corpus.md). Files are read as they are,
# code's indentation and all, cut into sections at line breaks, and written
# one section a line; the trainer packs them into full-length blocks. About
# one section in ten is held back to measure how well it learned.
CORPUS = os.path.join(dataset.FOLDER, "corpus")
SECTION = 20000          # characters a section, at most (about 5000 tokens)
BIGGEST = 20_000_000     # a file bigger than this (bytes) is left out: a log or a dump, not a corpus
CODE_FILES = (".py", ".js", ".ts", ".tsx", ".jsx", ".php", ".sh", ".bash", ".c", ".h", ".cpp", ".hpp", ".cc",
              ".rs", ".go", ".java", ".kt", ".cs", ".rb", ".lua", ".gd", ".lsl", ".sql", ".html", ".css",
              ".scss", ".json", ".yaml", ".yml", ".toml", ".ini", ".xml", ".vue", ".svelte")
PROSE_FILES = (".txt", ".md", ".rst", ".org", ".tex")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", "target", ".cache"}
# made by tools, not written: lock files and minified bundles teach nothing but noise
SKIP_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "composer.lock", "cargo.lock", "poetry.lock",
              "uv.lock", "gemfile.lock"}


def corpus_folder(name):
    """agent/dataset/corpus/<name>/: letters, numbers, - and _ (it goes into the file's name)."""
    name = str(name or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", name):
        raise ValueError(f"{name!r}: a corpus needs a name, letters, numbers, - and _ (my-code, novels)")
    return os.path.join(CORPUS, name)


def sections(text, size=SECTION):
    """The text cut into pieces of at most size characters, at line breaks
    (blank lines first), nothing inside changed: code keeps its indentation."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    out, cur = [], ""
    for block in re.split(r"(\n[ \t]*\n)", text):
        while len(block) > size:                    # one block bigger than a section: at line breaks
            cut = block.rfind("\n", 0, size)
            cut = cut if cut > 0 else size
            if cur:
                out.append(cur)
                cur = ""
            out.append(block[:cut])
            block = block[cut:].lstrip("\n")
        if cur and len(cur) + len(block) > size:
            out.append(cur)
            cur = ""
        cur += block
    if cur.strip():
        out.append(cur)
    return [s.strip("\n") for s in out if s.strip()]


def _read_corpus_file(path, rel):
    """The file's text for the corpus, or None (binary, too big, unreadable).
    Code starts with its path, so the model learns which file is which."""
    low = path.lower()
    try:
        if os.path.getsize(path) > BIGGEST:
            return None
        if low.endswith(".epub"):
            from core import epub
            book = epub.open_book(path)
            parts = [book.title] + [p for ch in book.chapters for p in ([ch.title] + list(ch.paragraphs)) if p]
            return "\n\n".join(p for p in parts if p)
        with open(path, "rb") as f:
            raw = f.read()
    except Exception:
        return None
    if b"\0" in raw[:4096]:
        return None                                  # binary
    text = raw.decode("utf-8", errors="replace")
    return f"{rel}\n\n{text}" if low.endswith(CODE_FILES) else text


def corpus_files(src):
    """Every file in the folder the corpus can use, sorted; hidden and build folders left out."""
    found = []
    for dp, dirs, fs in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for f in sorted(fs):
            low = f.lower()
            if (not f.startswith(".") and low.endswith(CODE_FILES + PROSE_FILES + (".epub",))
                    and low not in SKIP_FILES and not low.endswith((".min.js", ".min.css"))):
                found.append(os.path.join(dp, f))
    return found


def export_corpus(name, folder=OUT):
    """(files used, sections to train on, sections held back, characters, paths,
    files left out) for a corpus. ValueError when there's nothing to use."""
    src = corpus_folder(name)
    files = corpus_files(src) if os.path.isdir(src) else []
    if not files:
        raise ValueError(f"no files to learn from: put text, code or .epub files in {src}")
    train, test, seen, used, skipped, chars = [], [], set(), 0, 0, 0
    for path in files:
        rel = os.path.relpath(path, src)
        text = _read_corpus_file(path, rel)
        if not text or not text.strip():
            skipped += 1
            continue
        used += 1
        for piece in sections(text):
            key = hashlib.sha1(piece.encode()).hexdigest()
            if key in seen:                          # the same text twice (a copied file): once
                continue
            seen.add(key)
            chars += len(piece)
            (test if held_back(key) else train).append({"text": piece, "path": rel})
    if not train and test:
        train.append(test.pop())                     # one section, and it landed in the held-back side
    if not test and len(train) > 1:
        test.append(train.pop())                     # a small corpus still gets something to measure on
    if not train:
        raise ValueError(f"the files in {src} have no text to learn from")
    os.makedirs(folder, exist_ok=True)
    paths = {}
    for which, rows in (("train", train), ("test", test)):
        paths[which] = os.path.join(folder, f"corpus-{name}-{which}.jsonl")
        with open(paths[which], "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return used, len(train), len(test), chars, paths, skipped


def counts(path):
    """(replies to give, replies not to give) in an export file."""
    good = bad = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                if json.loads(line).get("label") is False:
                    bad += 1
                else:
                    good += 1
    return good, bad


def no_tools(path):
    """Lines not to give that carry no tools list (kept before every turn saved one)."""
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                n += row.get("label") is False and not row.get("tools")
    return n


def main(argv):
    if argv and argv[0] == "corpus":
        if len(argv) != 2:
            print("usage: python3 -m training.export corpus <name>   (files in agent/dataset/corpus/<name>/)",
                  file=sys.stderr)
            return 2
        try:
            used, n_train, n_test, chars, paths, skipped = export_corpus(argv[1])
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        print(f"corpus {argv[1]}: {used} files, {n_train} sections to train on, {n_test} held back to "
              f"measure it, about {chars // 4:,} tokens in all"
              + (f" ({skipped} files left out: binary, empty or bigger than {BIGGEST // 1_000_000} MB)"
                 if skipped else ""))
        print(f"  {paths['train']}\n  {paths['test']}")
        return 0
    if argv and argv[0] == "style" and len(argv) <= 2:
        try:
            pieces, chat, n_test, paths = export_style(argv[1] if len(argv) == 2 else "")
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        print(f"style: {pieces} pieces of text and {chat} of your chat examples to train on, "
              f"{n_test} pieces held back")
        print(f"  {paths['train']}\n  {paths['test']}")
        if not chat:
            print("  (no approved chat examples to mix in: the patch may make it narrate - "
                  "keep its strength low, /patches style 0.3)", file=sys.stderr)
        return 0
    if len(argv) != 1:
        print("usage: python3 -m training.export gesture|habit|style [name]|corpus <name>", file=sys.stderr)
        return 2
    try:
        n_train, n_test, paths = export(argv[0])
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    good, bad = counts(paths["train"])
    print(f"{argv[0]}: {n_train} to train on ({good} replies to give, {bad} not to give), "
          f"{n_test} held back for testing")
    print(f"  {paths['train']}\n  {paths['test']}")
    if good == 0:
        print("Nothing approved to train on yet (/good, /fix, the examples page).", file=sys.stderr)
        return 1
    if bad:
        bare = no_tools(paths["train"])
        if bare:
            print(f"  ({bare} of the ones not to give were kept before turns saved the tools that were "
                  f"offered: they still count, but a stall among them reads as a reply with no tools)")
    with open(paths["train"], encoding="utf-8") as f:
        longest = max((len(line) for line in f), default=0)
    print(f"  longest about {longest // 3:,} tokens (MAX_LEN in training/train.env leaves out longer ones)")
    if n_train < ENOUGH:
        print(f"  (a first patch wants {ENOUGH} to 500; fewer works as a trial run)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
