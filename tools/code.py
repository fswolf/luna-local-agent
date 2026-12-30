"""Finding your way around code: outlines, definitions, uses, errors.

search_files finds text; these know code. In a project's folder, with a
language server installed for the language (core/lsp.py: pyright,
typescript-language-server, intelephense, rust-analyzer, gopls,
clangd...), the answers are the language's own: the real definition of a
name, every use of that name and not of another with the same spelling,
the errors the language sees before anything runs. Anywhere else, or
with no server, they're worked out from the files themselves: Python's
own parser for Python, universal-ctags when it's installed, plain
patterns for the rest; every answer says which it was.

Reads like read_file: under your home, minus the places nothing reads,
asking when the turn has taken in outside content.
"""
import ast
import json
import os
import re
import shutil
import subprocess
import tempfile

from core import logbook
from core import lsp

from . import tool
from . import files

SKIP_DIRS = {"node_modules", "__pycache__", "venv", ".venv", "env", "dist", "build", "target", "vendor",
             ".git", ".hg", ".svn", ".idea", ".vscode", ".cache", "coverage", ".mypy_cache", ".pytest_cache"}
CODE = (".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".php", ".rs", ".go",
        ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".java", ".kt", ".cs", ".rb", ".lua", ".gd", ".sh",
        ".bash", ".swift", ".dart", ".scala", ".zig")
MAX_FILES = 400            # files looked through for a name
OUTLINE_FILES = 40         # files in a folder's outline
MAX_LINES = 120            # lines in any answer
FILE_BYTES = 1_000_000     # a file bigger than this isn't parsed


def _code(name):
    return name.lower().endswith(CODE)


def _files_in(folder, limit=MAX_FILES):
    """The code files under a folder, skipping what's built or installed."""
    out = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for n in sorted(names):
            if _code(n) and not n.startswith("."):
                out.append(os.path.join(root, n))
                if len(out) >= limit:
                    return out
    return out


def _allowed(full):
    """A file the deny list lets through (keys, credentials... never)."""
    try:
        files.resolve(full)
        return True
    except files.Refused:
        return False


def _text(full):
    try:
        if os.path.getsize(full) > FILE_BYTES:
            return None
        with open(full, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return data.decode("utf-8", "replace") if files._is_text(data) else None


def _project_root(full):
    """The project folder a path is in, for a language server; '' when none."""
    from mind import coding

    p = coding.project_at(full)
    return os.path.realpath(p["workspace"]) if p else ""


def _start(full, what):
    """(full path, None) when the path is readable, else (None, why not)."""
    try:
        full = files.resolve(full)
    except files.Refused as e:
        return None, f"Refused: {e}"
    if not os.path.exists(full):
        return None, f"{files._display(full)} doesn't exist."
    if full == files.HOME:
        return None, "That's the whole home folder - pick the folder the code is in."
    if not files._ask_read(what, full):
        return None, files.denial("The user didn't allow that - not read. Don't retry.")
    return full, None


# ---------------------------------------------------------------------------
# Outlines without a language server
# ---------------------------------------------------------------------------
def _python_outline(text):
    """[(depth, kind, name, line 0-based, detail)] from Python's own parser."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    out = []

    def args(fn):
        a = fn.args
        names = [x.arg for x in a.posonlyargs + a.args]
        if a.vararg:
            names.append("*" + a.vararg.arg)
        names += [x.arg for x in a.kwonlyargs]
        if a.kwarg:
            names.append("**" + a.kwarg.arg)
        return "(" + ", ".join(names) + ")"

    def walk(nodes, depth, in_class):
        for n in nodes:
            if isinstance(n, ast.ClassDef):
                out.append((depth, "class", n.name, n.lineno - 1, ""))
                walk(n.body, depth + 1, True)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.append((depth, "method" if in_class else "function", n.name, n.lineno - 1, args(n)))
                walk(n.body, depth + 1, False)
            elif depth == 0 and isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name) and t.id.isupper():
                        out.append((0, "constant", t.id, n.lineno - 1, ""))

    walk(tree.body, 0, False)
    return out


def _ctags_outline(full):
    ctags = shutil.which("ctags")
    if not ctags:
        return None
    try:
        r = subprocess.run([ctags, "--output-format=json", "--fields=+nKSZ", "-f", "-", full],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or '"_type"' not in r.stdout:
        return None                                  # not universal-ctags (exuberant has no JSON)
    out = []
    for line in r.stdout.splitlines():
        try:
            t = json.loads(line)
        except ValueError:
            continue
        if t.get("_type") != "tag":
            continue
        depth = 1 if t.get("scope") else 0
        out.append((depth, t.get("kind", "symbol"), t.get("name", ""), int(t.get("line", 1)) - 1,
                    t.get("signature", "")))
    return sorted(out, key=lambda x: x[3])


# plain patterns, by file ending: (kind, pattern with the name as group 1)
_PATTERNS = {
    (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"): [
        ("class", r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)"),
        ("function", r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)"),
        ("function", r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)"),
        ("interface", r"^\s*(?:export\s+)?interface\s+([A-Za-z_$][\w$]*)"),
        ("type", r"^\s*(?:export\s+)?type\s+([A-Za-z_$][\w$]*)\s*="),
        ("method", r"^\s+(?:static\s+|async\s+|get\s+|set\s+|public\s+|private\s+|protected\s+)*([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{\s*$"),
    ],
    (".php",): [
        ("class", r"^\s*(?:abstract\s+|final\s+)?class\s+(\w+)"),
        ("interface", r"^\s*interface\s+(\w+)"),
        ("trait", r"^\s*trait\s+(\w+)"),
        ("function", r"^\s*(?:public\s+|private\s+|protected\s+|static\s+|final\s+|abstract\s+)*function\s+&?\s*(\w+)"),
    ],
    (".rs",): [
        ("function", r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(\w+)"),
        ("struct", r"^\s*(?:pub(?:\([^)]*\))?\s+)?struct\s+(\w+)"),
        ("enum", r"^\s*(?:pub(?:\([^)]*\))?\s+)?enum\s+(\w+)"),
        ("trait", r"^\s*(?:pub(?:\([^)]*\))?\s+)?trait\s+(\w+)"),
        ("impl", r"^\s*impl(?:<[^>]*>)?\s+(?:[\w:<>]+\s+for\s+)?(\w+)"),
    ],
    (".go",): [
        ("function", r"^func\s+(?:\([^)]*\)\s*)?(\w+)"),
        ("type", r"^type\s+(\w+)"),
    ],
    (".gd",): [
        ("class", r"^\s*class(?:_name)?\s+(\w+)"),
        ("function", r"^\s*(?:static\s+)?func\s+(\w+)"),
        ("signal", r"^\s*signal\s+(\w+)"),
    ],
    (".sh", ".bash"): [
        ("function", r"^\s*(?:function\s+)?([A-Za-z_][\w-]*)\s*\(\)\s*\{?"),
    ],
    (".lua",): [
        ("function", r"^\s*(?:local\s+)?function\s+([\w.:]+)"),
    ],
    (".rb",): [
        ("class", r"^\s*class\s+([\w:]+)"),
        ("module", r"^\s*module\s+([\w:]+)"),
        ("method", r"^\s*def\s+(?:self\.)?(\w+[?!=]?)"),
    ],
    (".java", ".kt", ".cs", ".swift", ".dart", ".scala"): [
        ("class", r"^\s*(?:[\w@]+\s+)*(?:class|interface|enum|struct|record|object)\s+(\w+)"),
        ("method", r"^\s*(?:[\w@<>\[\],]+\s+)+(\w+)\s*\([^;]*\)\s*(?:throws [\w., ]+)?\s*\{?\s*$"),
        ("function", r"^\s*(?:\w+\s+)*fun\s+(?:<[^>]*>\s*)?(?:\w+\.)?(\w+)"),
        ("function", r"^\s*func\s+(\w+)"),
    ],
    (".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh"): [
        ("struct", r"^\s*(?:typedef\s+)?(?:struct|class|union|enum)\s+(\w+)\s*(?:[:{]|$)"),
        ("function", r"^(?!\s*(?:if|for|while|switch|return|else)\b)[\w\s\*&:<>,]+?\b(\w+)\s*\([^;]*\)\s*\{?\s*$"),
    ],
    (".zig",): [
        ("function", r"^\s*(?:pub\s+)?fn\s+(\w+)"),
    ],
}
_NOT_NAMES = {"if", "for", "while", "switch", "return", "catch", "function", "else", "new", "typeof"}


def _pattern_outline(full, text):
    low = full.lower()
    rules = next((r for ends, r in _PATTERNS.items() if low.endswith(ends)), None)
    if not rules:
        return []
    compiled = [(k, re.compile(p)) for k, p in rules]
    out = []
    for n, line in enumerate(files.lines_of(text)):
        for kind, rx in compiled:
            m = rx.match(line)
            if m and m.group(1) not in _NOT_NAMES:
                indent = len(line) - len(line.lstrip())
                out.append((1 if indent else 0, kind, m.group(1), n, ""))
                break
    return out


def outline(full, root=""):
    """(symbols [(depth, kind, name, line, detail)], how) for one file."""
    if root:
        try:
            found = lsp.document_symbols(full, root)
            if found:
                return found, "the language server"
            # nothing: a server still reading the project, or one that doesn't do outlines
        except (lsp.Unavailable, OSError) as e:
            logbook.info("code", "outline without a language server (%s): %s", full, e)
    text = _text(full)
    if text is None:
        return [], "unreadable"
    if full.lower().endswith((".py", ".pyi")):
        found = _python_outline(text)
        if found is not None:
            return found, "Python's parser"
    found = _ctags_outline(full)
    if found is not None:
        return found, "ctags"
    return _pattern_outline(full, text), "patterns"


def _render_outline(full, symbols, lines_left):
    out = [files._display(full)]
    for depth, kind, name, line, detail in symbols:
        if kind == "variable" and depth > 0:
            continue                                   # parameters and locals: noise in an outline
        out.append(f"  {line + 1:>5}  {'  ' * depth}{kind} {name}{detail if detail.startswith('(') else ''}")
        if len(out) > lines_left:
            out.append("  ... (more)")
            break
    return out


# ---------------------------------------------------------------------------
# The tools
# ---------------------------------------------------------------------------
@tool(
    "code_outline",
    "The outline of code: its classes, functions and methods with their line numbers. For one "
    "file, or every code file in a folder. Use it to find your way around before reading, instead "
    "of reading whole files.",
    {"path": {"type": "string", "description": "A code file, or a folder of code. ~ means home."}},
    required=("path",),
    available=files._can_read,
    why=files._why_read,
)
def _code_outline(path):
    full, why = _start(path, "outline")
    if why:
        return why
    if os.path.isfile(full):
        symbols, how = outline(full, _project_root(full))
        if not symbols:
            return f"{files._display(full)}: no classes or functions found ({how})."
        return "\n".join(_render_outline(full, symbols, MAX_LINES)) + f"\n(from {how})"
    lines, hows, found = [], set(), _files_in(full, OUTLINE_FILES + 1)
    for f in found[:OUTLINE_FILES]:
        if not _allowed(f):
            continue
        symbols, how = outline(f)                     # a folder: no server per file, it's an overview
        hows.add(how)
        if symbols:
            lines += _render_outline(f, [s for s in symbols if s[0] == 0], 12)
        if len(lines) > MAX_LINES:
            lines.append("... (more: outline a smaller folder or one file)")
            break
    if not lines:
        return f"No code files with classes or functions in {files._display(full)}."
    more = f"\n({len(found)}+ code files: only the first {OUTLINE_FILES})" if len(found) > OUTLINE_FILES else ""
    return "\n".join(lines) + more + f"\n(top level only; outline one file for its methods. From {', '.join(sorted(hows))})"


def _line_of(full, line):
    text = _text(full) if _allowed(full) else None
    if text is None:
        return ""
    rows = files.lines_of(text)
    return rows[line].strip()[:200] if 0 <= line < len(rows) else ""


def _where(full, line, extra=""):
    home = files.HOME
    shown = files._display(full) if full == home or full.startswith(home + os.sep) else full
    code = _line_of(full, line)
    return f"{shown}:{line + 1}{extra}" + (f"  {code}" if code else "")


def _languages_in(scope):
    """{language: a file of it} in a file or folder, most files first."""
    found = {}
    counts = {}
    for f in ([scope] if os.path.isfile(scope) else _files_in(scope, 200)):
        lang = lsp.language_of(f)
        if lang:
            found.setdefault(lang, f)
            counts[lang] = counts.get(lang, 0) + 1
    return {lang: found[lang] for lang in sorted(found, key=lambda x: -counts[x])}


def _defined_lsp(name, scope, root):
    """[(path, line, column, kind, container)] from the language servers, or None without any."""
    got, asked = [], False
    for lang, sample in list(_languages_in(scope).items())[:2]:
        try:
            for sym, kind, p, ln, col, container in lsp.workspace_symbols(name, sample, root):
                if sym == name and p:
                    got.append((os.path.realpath(p), ln, col, kind, container))
            asked = True
        except lsp.Unavailable as e:
            logbook.info("code", "no server answer for %s: %s", lang, e)
    if not asked:
        return None
    from mind import workspace

    inside = [g for g in got if workspace.inside(g[0], scope)]
    return inside or got


def _defined_static(name, scope):
    out = []
    for f in ([scope] if os.path.isfile(scope) else _files_in(scope)):
        if not _allowed(f):
            continue
        symbols, _how = outline(f)
        for _depth, kind, sym, line, _detail in symbols:
            if sym == name:
                out.append((f, line, 0, kind, ""))
    return out


@tool(
    "find_definition",
    "Where a class, function, method or variable is defined, by its name. Searches a project "
    "folder (or one file) and gives the file and line. Use it instead of searching the text when "
    "you know the name.",
    {"name": {"type": "string", "description": "The exact name: 'make_texture', 'Player'."},
     "path": {"type": "string", "description": "The folder (or file) to look in. ~ means home."}},
    required=("name", "path"),
    available=files._can_read,
    why=files._why_read,
)
def _find_definition(name, path):
    name = str(name or "").strip().split(".")[-1].split("::")[-1].strip("()")
    if not re.fullmatch(r"[A-Za-z_$][\w$]*[?!]?", name or ""):
        return "Give the name alone, like make_texture or Player."
    scope, why = _start(path, "search")
    if why:
        return why
    root = _project_root(scope)
    found, how = (_defined_lsp(name, scope, root), "the language server") if root else (None, "")
    if not found:
        # no server, or one that found nothing (still reading a big project, or the
        # name is in a language it doesn't cover): read the files themselves
        why = "the language server found none, so " if found == [] else ""
        found, how = _defined_static(name, scope), why + "reading the files"
    if not found:
        return f"No definition of {name} found in {files._display(scope)} ({how})."
    lines = [_where(p, ln, f"  {kind}" + (f" in {container}" if container else "")) for p, ln, _c, kind, container
             in found[:30]]
    return "\n".join(lines) + f"\n(from {how})"


@tool(
    "find_references",
    "Every place a class, function, method or variable is used, by its name. In a project with "
    "a language server these are real uses of that one definition; without one, lines where the "
    "word appears. Use it before renaming or changing how something is called.",
    {"name": {"type": "string", "description": "The exact name."},
     "path": {"type": "string", "description": "The folder (or file) to look in. ~ means home."}},
    required=("name", "path"),
    available=files._can_read,
    why=files._why_read,
)
def _find_references(name, path):
    name = str(name or "").strip().split(".")[-1].split("::")[-1].strip("()")
    if not re.fullmatch(r"[A-Za-z_$][\w$]*[?!]?", name or ""):
        return "Give the name alone, like make_texture or Player."
    scope, why = _start(path, "search")
    if why:
        return why
    root = _project_root(scope)
    if root:
        asked = _defined_lsp(name, scope, root)          # None: no server for these files
        defs = asked or []
        refs, failed = [], False
        for p, ln, col, _kind, _container in defs[:3]:
            try:
                refs += lsp.references(p, ln, col, root)
            except lsp.Unavailable as e:
                logbook.info("code", "references for %s: %s", name, e)
                failed = True
        if refs:
            seen, lines = set(), []
            for p, ln, _col in sorted(set((os.path.realpath(p), ln, c) for p, ln, c in refs)):
                if (p, ln) in seen:
                    continue
                seen.add((p, ln))
                lines.append(_where(p, ln))
            more = f"\n... and {len(lines) - MAX_LINES} more" if len(lines) > MAX_LINES else ""
            return "\n".join(lines[:MAX_LINES]) + more + f"\n({len(lines)} uses, from the language server)"
        if defs and not failed:
            return f"{name} is defined but not used anywhere in the project (the language server)."
        why_not = ("the language server couldn't answer" if failed else
                   "no language server installed for this code" if asked is None else
                   "the language server doesn't know the name")
    else:
        why_not = "no language server here (not a project's folder)"
    # without a server's answer: the word, whole, in the code files
    rx = re.compile(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])")
    lines = []
    for f in ([scope] if os.path.isfile(scope) else _files_in(scope)):
        if not _allowed(f):
            continue
        text = _text(f)
        if text is None:
            continue
        for n, line in enumerate(files.lines_of(text)):
            if rx.search(line):
                lines.append(f"{files._display(f)}:{n + 1}  {line.strip()[:200]}")
    if not lines:
        return f"{name} doesn't appear in the code in {files._display(scope)}."
    more = f"\n... and {len(lines) - MAX_LINES} more" if len(lines) > MAX_LINES else ""
    return ("\n".join(lines[:MAX_LINES]) + more +
            f"\n({len(lines)} lines with the word {name}: {why_not}, so some may be "
            "another thing with the same name, or text in a comment or string)")


# checks without a language server: (endings, command, how its output names the problem)
_LINTERS = (
    ((".js", ".mjs", ".cjs"), ["node", "--check"]),
    ((".php",), ["php", "-l"]),
    ((".sh", ".bash"), ["bash", "-n"]),
    ((".rb",), ["ruby", "-c"]),
    ((".lua",), ["luac", "-p"]),
)


# a .js that's a module (a page's <script type="module">): node --check calls some of those wrong
# and passes others unread, so they're checked under a name it reads as one
_MODULE = re.compile(r"^\s*(?:import\s*[\w{*\"']|export\s*[\w{*])", re.M)


def _lint(full):
    """The file's syntax, by the language's own program: (lines, how), or None when there's none
    here for it. Nothing in the file runs."""
    low = full.lower()
    for ends, argv in _LINTERS:
        if not low.endswith(ends) or not shutil.which(argv[0]):
            continue
        how, shown = " ".join(argv), files._display(full)

        def run(path):
            r = subprocess.run(argv + [path], capture_output=True, text=True, errors="replace", timeout=30)
            return r.returncode, (r.stderr + r.stdout).replace(path, shown)
        try:
            if argv[0] == "node" and low.endswith(".js") and _MODULE.search(_text(full) or ""):
                with tempfile.TemporaryDirectory() as folder:
                    module = os.path.join(folder, "module.mjs")
                    shutil.copyfile(full, module)
                    code, out = run(module)
            else:
                code, out = run(full)
        except (OSError, subprocess.SubprocessError) as e:
            logbook.warn("code", "couldn't run %s: %s", argv[0], e)
            return None
        if not code:
            return [], how
        return [line for line in out.splitlines() if line.strip()
                and not re.match(r"\s+at |Node\.js v|Errors parsing |node:internal", line)][:40], how
    return None


def errors_now(full, root):
    """The errors in a file just written, for the write's result: (lines, how). From the language
    server; without one, whether it parses, for the kinds write_file doesn't check itself."""
    found, how = diagnostics(full, root, errors_only=True)
    if found is None and not full.lower().endswith((".sh", ".bash")):
        return _lint(full) or ([], "")
    return found or [], how


def _check_static(full):
    """What can be checked without a language server: (lines, how)."""
    low = full.lower()
    if low.endswith((".py", ".pyi")):
        try:
            import pyflakes.api
            import pyflakes.reporter
            import io

            out, err = io.StringIO(), io.StringIO()
            pyflakes.api.checkPath(full, pyflakes.reporter.Reporter(out, err))
            found = [line.replace(full + ":", "line ", 1) for line in (out.getvalue() + err.getvalue()).splitlines()
                     if line.strip()]
            return found, "pyflakes"
        except ImportError:
            pass
    linted = _lint(full)
    if linted:
        return linted
    text = _text(full)
    if text is None:
        return ["isn't readable text"], "nothing"
    said = files._check(full, text)
    if said.startswith(files.CHECK_FAILED):
        return [said], "a syntax check"
    if said:
        return [], "a syntax check"
    return None, ""


def diagnostics(full, root, errors_only=False):
    """(lines, how) from the language server, or (None, why not)."""
    try:
        found = lsp.diagnose(full, root)
    except lsp.Unavailable as e:
        return None, str(e)
    keep = [d for d in found if d[0] == "error" or (not errors_only and d[0] == "warning")]
    return [f"line {ln + 1}:{col + 1} {sev}: {msg}" + (f" ({src})" if src else "")
            for sev, ln, col, msg, src in keep], "the language server"


@tool(
    "check_code",
    "The errors in a code file as the language sees them, before running it: misspelled names, "
    "wrong types, missing imports, syntax. Use it after changing code, and when something fails "
    "and you don't know why.",
    {"path": {"type": "string", "description": "The code file. ~ means home."}},
    required=("path",),
    available=files._can_read,
    why=files._why_read,
)
def _check_code(path):
    full, why = _start(path, "check")
    if why:
        return why
    if not os.path.isfile(full):
        return f"{files._display(full)} is a folder - give one file."
    root = _project_root(full)
    lines, how = diagnostics(full, root) if root else (None, "")
    note = ""
    if lines is None:
        note = f" (no language server: {how})" if root and how else ""
        lines, how = _check_static(full)
        if lines is None:
            return f"There's no check here for {os.path.basename(full)}'s kind of file{note}."
    if not lines:
        return f"No errors found in {files._display(full)} ({how}){note}."
    more = f"\n... and {len(lines) - 40} more" if len(lines) > 40 else ""
    return f"{files._display(full)} ({how}){note}:\n" + "\n".join(lines[:40]) + more
