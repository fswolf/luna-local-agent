"""Language servers: what an editor knows about code, for the code tools.

A language server (pyright, typescript-language-server, intelephense,
rust-analyzer, gopls, clangd...) reads a whole project and answers
questions about it: where a name is defined, everything that uses it,
the outline of a file, and the errors the language itself sees (a typo
in a name, a wrong type, a missing import) before anything is run. This
is a small client for that protocol (LSP: JSON-RPC over the server's
stdin and stdout) and a pool of servers, one per project folder and
language, started on first use and stopped after IDLE seconds unused.

Only for a project's folder (mind/workspace.py): a language server reads
every file in its folder, and some run the project's own build scripts
(rust-analyzer) or plugins named in its config (TypeScript), so it's
started where you've said work happens, never on any folder at all.
None installed, or a folder that isn't a project's: the code tools fall
back to reading the code themselves (tools/code.py).

Servers are found on PATH, plus the places pip and npm put them for you.
"""
import atexit
import itertools
import json
import os
import pathlib
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from core import logbook

IDLE = 600                 # seconds a server is kept unused
MAX_SERVERS = 4
START_SECONDS = 60         # initialize can take a while on a big project
ASK_SECONDS = 20
DIAGNOSE_SECONDS = 8       # how long to wait for a file's errors

# language -> (file endings, [(program, arguments)] in the order they're tried)
LANGUAGES = {
    "python": ((".py", ".pyi"), [("pyright-langserver", ["--stdio"]), ("basedpyright-langserver", ["--stdio"]),
                                 ("pylsp", []), ("jedi-language-server", [])]),
    # typescript-language-server drives TypeScript's tsserver (TypeScript 6 and older);
    # TypeScript 7 (the native one) is its own server: tsc --lsp
    "typescript": ((".ts", ".tsx", ".mts", ".cts"), [("typescript-language-server", ["--stdio"]),
                                                       ("tsc", ["--lsp", "--stdio"])]),
    "javascript": ((".js", ".jsx", ".mjs", ".cjs"), [("typescript-language-server", ["--stdio"]),
                                                      ("tsc", ["--lsp", "--stdio"])]),
    "php": ((".php",), [("intelephense", ["--stdio"]), ("phpactor", ["language-server"])]),
    "rust": ((".rs",), [("rust-analyzer", [])]),
    "go": ((".go",), [("gopls", [])]),
    "c": ((".c", ".h"), [("clangd", [])]),
    "cpp": ((".cc", ".cpp", ".cxx", ".hpp", ".hh"), [("clangd", [])]),
    "shellscript": ((".sh", ".bash"), [("bash-language-server", ["start"])]),
}
# what to install, for the message when there's none
INSTALL = {
    "python": "pyright (npm install -g pyright) or python-lsp-server (pip install python-lsp-server)",
    "typescript": "typescript-language-server (npm install -g typescript typescript-language-server)",
    "javascript": "typescript-language-server (npm install -g typescript typescript-language-server)",
    "php": "intelephense (npm install -g intelephense)",
    "rust": "rust-analyzer (rustup component add rust-analyzer)",
    "go": "gopls (go install golang.org/x/tools/gopls@latest)",
    "c": "clangd (your distribution's clang-tools package)",
    "cpp": "clangd (your distribution's clang-tools package)",
    "shellscript": "bash-language-server (npm install -g bash-language-server)",
}
SYMBOL_KINDS = {1: "file", 2: "module", 3: "namespace", 4: "package", 5: "class", 6: "method", 7: "property",
                8: "field", 9: "constructor", 10: "enum", 11: "interface", 12: "function", 13: "variable",
                14: "constant", 15: "string", 16: "number", 17: "boolean", 18: "array", 19: "object", 20: "key",
                21: "null", 22: "enum member", 23: "struct", 24: "event", 25: "operator", 26: "type parameter"}
SEVERITY = {1: "error", 2: "warning", 3: "info", 4: "hint"}


class Unavailable(Exception):
    """No server for this: the caller falls back."""


def language_of(path):
    low = str(path).lower()
    for lang, (endings, _servers) in LANGUAGES.items():
        if low.endswith(endings):
            return lang
    return ""


def _extra_bins():
    """Where servers get installed besides PATH: the places pip, npm, cargo
    and go put them for you."""
    home = os.path.expanduser("~")
    return [os.path.join(home, p) for p in (".local/bin", ".npm-global/bin", ".cargo/bin", "go/bin",
                                             ".bun/bin", ".deno/bin")]


def _search_path(root=""):
    """PATH for finding and starting a server: the project's own
    node_modules/.bin first (a server added to the project), then PATH,
    then _extra_bins."""
    mine = [os.path.join(root, "node_modules", ".bin")] if root else []
    return os.pathsep.join(mine + [os.environ.get("PATH", "")] + _extra_bins())


_versions = {}


def _major(program):
    """A program's major version from --version (cached), or 0."""
    if program not in _versions:
        try:
            out = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=10).stdout
            m = re.search(r"(\d+)\.\d+", out or "")
            _versions[program] = int(m.group(1)) if m else 0
        except (OSError, subprocess.SubprocessError):
            _versions[program] = 0
    return _versions[program]


def _tsserver(root, tsc):
    """TypeScript's tsserver.js for typescript-language-server: the project's
    own, or the one beside a tsc on PATH. '' when there's none (TypeScript 7
    has none: it's its own server)."""
    local = os.path.join(root, "node_modules", "typescript", "lib", "tsserver.js")
    if os.path.isfile(local):
        return local
    if tsc:
        lib = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(tsc))), "lib", "tsserver.js")
        if os.path.isfile(lib):
            return lib
    return ""


def find_server(lang, root=""):
    """(program path, arguments, initialization options) for a language, or None."""
    path = _search_path(root)
    for program, args in LANGUAGES.get(lang, ((), []))[1]:
        found = shutil.which(program, path=path)
        if not found:
            continue
        if program == "typescript-language-server":
            server = _tsserver(root, shutil.which("tsc", path=path))
            if not server:
                continue                      # nothing for it to drive
            return found, list(args), {"tsserver": {"path": server}}
        if program == "tsc" and _major(found) < 7:
            continue                          # only the native TypeScript has --lsp
        return found, list(args), {}
    return None


def uri(path):
    """A file's URI (file:///home/..., file:///C:/... on Windows)."""
    return pathlib.Path(os.path.abspath(path)).as_uri()


def path_of(u):
    """The path a file URI names, or ''."""
    p = urlparse(u)
    if p.scheme != "file":
        return ""
    return url2pathname(p.path) if os.name == "nt" else unquote(p.path)


# ---------------------------------------------------------------------------
# One server
# ---------------------------------------------------------------------------
class Server:
    def __init__(self, lang, root, program, args, options=None):
        self.lang, self.root = lang, os.path.realpath(root)
        self.name = os.path.basename(program)
        self.lock = threading.Lock()              # writes to its stdin
        self.files_lock = threading.Lock()        # what it has open (a turn and a work step can both ask)
        self.ids = itertools.count(1)             # thread-safe: next() on a count is atomic in CPython
        self.waiting = {}                         # id -> [Event, result, error]
        self.opened = {}                          # path -> (version, mtime)
        self.diagnostics = {}                     # path -> [diagnostic]
        self.diag_seen = {}                       # path -> Event, set on each publish
        self.used = time.monotonic()
        self.dead = False
        env = dict(os.environ, PATH=_search_path(self.root))
        self.proc = subprocess.Popen([program, *args], cwd=self.root, env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     start_new_session=os.name != "nt")
        threading.Thread(target=self._read, daemon=True, name=f"lsp-{self.name}").start()
        try:
            result = self._initialize(options or {})
        except Unavailable:
            self.stop()
            raise
        if result is None:
            self.stop()
            raise Unavailable(f"{self.name} didn't start")
        self.caps = (result or {}).get("capabilities") or {}
        self.notify("initialized", {})

    def _initialize(self, options):
        return self.request("initialize", {
            "processId": os.getpid(),
            "rootUri": uri(self.root), "rootPath": self.root,
            "workspaceFolders": [{"uri": uri(self.root), "name": os.path.basename(self.root)}],
            "capabilities": {
                "textDocument": {
                    "synchronization": {"didSave": False},
                    "publishDiagnostics": {"relatedInformation": False},
                    "diagnostic": {"dynamicRegistration": False},
                    "definition": {"linkSupport": False},
                    "references": {},
                    "documentSymbol": {"hierarchicalDocumentSymbolSupport": True},
                },
                "workspace": {"symbol": {}, "configuration": True, "workspaceFolders": True},
                "window": {"workDoneProgress": False},
            },
            "initializationOptions": options,
        }, timeout=START_SECONDS)

    # -- the wire ---------------------------------------------------------
    def _send(self, message):
        data = json.dumps(message).encode("utf-8")
        with self.lock:
            if self.dead:
                raise Unavailable(f"{self.name} has stopped")
            try:
                self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
                self.proc.stdin.flush()
            except (OSError, ValueError):
                self.dead = True
                raise Unavailable(f"{self.name} has stopped")

    def _read(self):
        out = self.proc.stdout
        try:
            while True:
                length = None
                while True:
                    line = out.readline()
                    if not line:
                        raise EOFError
                    line = line.strip()
                    if not line:
                        break
                    if line.lower().startswith(b"content-length:"):
                        length = int(line.split(b":", 1)[1])
                if length is None:
                    continue
                body = out.read(length)
                try:
                    self._handle(json.loads(body))
                except ValueError:
                    continue
        except (EOFError, OSError, ValueError):
            pass
        self.dead = True
        for event, *_rest in list(self.waiting.values()):
            event.set()

    def _handle(self, msg):
        if "id" in msg and ("result" in msg or "error" in msg) and "method" not in msg:
            slot = self.waiting.get(msg["id"])
            if slot:
                slot[1], slot[2] = msg.get("result"), msg.get("error")
                slot[0].set()
            return
        method = msg.get("method", "")
        if "id" in msg:                       # the server asking us something: always answer
            params = msg.get("params") or {}
            result = [None] * len(params.get("items") or []) if method == "workspace/configuration" else None
            try:
                self._send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
            except Unavailable:
                pass
            return
        if method == "textDocument/publishDiagnostics":
            params = msg.get("params") or {}
            path = os.path.realpath(path_of(params.get("uri", "")))
            self.diagnostics[path] = params.get("diagnostics") or []
            self.diag_seen.setdefault(path, threading.Event()).set()

    def request(self, method, params, timeout=ASK_SECONDS):
        self.used = time.monotonic()
        rid = next(self.ids)
        slot = self.waiting[rid] = [threading.Event(), None, None]
        try:
            self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
            if not slot[0].wait(timeout):
                raise Unavailable(f"{self.name} didn't answer {method} in {timeout} s")
        finally:
            self.waiting.pop(rid, None)
        if self.dead and slot[1] is None and slot[2] is None:
            raise Unavailable(f"{self.name} has stopped")
        if slot[2]:
            raise Unavailable(f"{self.name}: {slot[2].get('message', 'error')}")
        return slot[1]

    def notify(self, method, params):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    # -- files ------------------------------------------------------------
    def sync(self, path):
        """The server has this file as it is on disk now."""
        path = os.path.realpath(path)
        with self.files_lock:
            self._sync(path)

    def _sync(self, path):
        try:
            mtime = os.path.getmtime(path)
            version, seen = self.opened.get(path, (0, None))
            if seen == mtime:
                return
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            raise Unavailable(f"can't read {os.path.basename(path)}: {e.strerror}")
        self.diag_seen.setdefault(path, threading.Event()).clear()
        if not version:
            self.notify("textDocument/didOpen", {"textDocument": {
                "uri": uri(path), "languageId": language_of(path) or self.lang, "version": 1, "text": text}})
            self.opened[path] = (1, mtime)
        else:
            self.notify("textDocument/didChange", {"textDocument": {"uri": uri(path), "version": version + 1},
                                                   "contentChanges": [{"text": text}]})
            self.opened[path] = (version + 1, mtime)

    def stop(self):
        if not self.dead:
            try:
                self.request("shutdown", None, timeout=3)
                self.notify("exit", None)
            except Unavailable:
                pass
        self.dead = True
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# The pool
# ---------------------------------------------------------------------------
_servers = {}              # (root, program) -> Server
_failed = {}               # (root, program) -> monotonic time it last failed to start
_pool_lock = threading.Lock()
RETRY = 300                # seconds before a server that failed to start is tried again


def server_for(path, root):
    """The running server for a file in a project folder, started if needed.
    Raises Unavailable (no language, none installed, it didn't start)."""
    lang = language_of(path)
    if not lang:
        raise Unavailable("not a language with a server here")
    found = find_server(lang, root)
    if not found:
        raise Unavailable(f"no language server for {lang} is installed; for one: {INSTALL[lang]}")
    program, args, options = found
    key = (os.path.realpath(root), program)
    with _pool_lock:
        _reap()
        server = _servers.get(key)
        if server and not server.dead:
            server.used = time.monotonic()
            return server
        if time.monotonic() - _failed.get(key, -RETRY) < RETRY:
            raise Unavailable(f"{os.path.basename(program)} failed to start a moment ago")
        if len(_servers) >= MAX_SERVERS:
            oldest = min(_servers, key=lambda k: _servers[k].used)
            _servers.pop(oldest).stop()
        try:
            server = Server(lang, root, program, args, options)
        except (OSError, Unavailable) as e:
            _failed[key] = time.monotonic()
            logbook.warn("lsp", "%s in %s: %s", os.path.basename(program), root, e)
            raise Unavailable(f"{os.path.basename(program)} didn't start: {e}")
        _servers[key] = server
        logbook.info("lsp", "started %s for %s", server.name, root)
        return server


def _reap():
    now = time.monotonic()
    for key, server in list(_servers.items()):
        if server.dead or now - server.used > IDLE:
            _servers.pop(key)
            server.stop()


def _reaper():
    """Stops servers left unused for IDLE seconds, even when nothing asks again."""
    while True:
        time.sleep(60)
        with _pool_lock:
            _reap()


threading.Thread(target=_reaper, daemon=True, name="lsp-reaper").start()


def stop_all():
    with _pool_lock:
        for server in _servers.values():
            server.stop()
        _servers.clear()


atexit.register(stop_all)


# ---------------------------------------------------------------------------
# The questions the code tools ask
# ---------------------------------------------------------------------------
def _loc(item):
    """(path, line, column) from a Location or LocationLink, 0-based."""
    target = item.get("targetUri") or item.get("uri") or ""
    rng = item.get("targetSelectionRange") or item.get("range") or {}
    start = rng.get("start") or {}
    return path_of(target), int(start.get("line", 0)), int(start.get("character", 0))


def definition(path, line, column, root):
    """Where the name at (line, column) is defined: [(path, line, column)]."""
    server = server_for(path, root)
    server.sync(path)
    got = server.request("textDocument/definition", {"textDocument": {"uri": uri(path)},
                                                     "position": {"line": line, "character": column}})
    items = got if isinstance(got, list) else [got] if got else []
    return [_loc(i) for i in items]


def references(path, line, column, root):
    server = server_for(path, root)
    server.sync(path)
    got = server.request("textDocument/references", {
        "textDocument": {"uri": uri(path)}, "position": {"line": line, "character": column},
        "context": {"includeDeclaration": True}}) or []
    return [_loc(i) for i in got]


def workspace_symbols(name, sample, root):
    """Symbols named like name in the project, through the server for
    sample's language: [(name, kind, path, line, column, container)]."""
    server = server_for(sample, root)
    server.sync(sample)                      # some servers only index once a file of theirs is open
    got = server.request("workspace/symbol", {"query": name}) or []
    out = []
    for s in got:
        p, ln, col = _loc(s.get("location") or {})
        out.append((s.get("name", ""), SYMBOL_KINDS.get(s.get("kind"), "symbol"), p, ln, col,
                    s.get("containerName") or ""))
    return out


def document_symbols(path, root):
    """The outline of a file: [(depth, kind, name, line, detail)]."""
    server = server_for(path, root)
    server.sync(path)
    got = server.request("textDocument/documentSymbol", {"textDocument": {"uri": uri(path)}}) or []
    out = []

    def walk(items, depth):
        for s in sorted(items, key=lambda s: ((s.get("selectionRange") or s.get("range") or
                                                (s.get("location") or {}).get("range") or {})
                                               .get("start", {}).get("line", 0))):
            rng = s.get("selectionRange") or s.get("range") or (s.get("location") or {}).get("range") or {}
            out.append((depth, SYMBOL_KINDS.get(s.get("kind"), "symbol"), s.get("name", ""),
                        int((rng.get("start") or {}).get("line", 0)), s.get("detail") or ""))
            walk(s.get("children") or [], depth + 1)

    walk(got, 0)
    return out


def diagnose(path, root, wait=DIAGNOSE_SECONDS):
    """The errors and warnings the server sees in a file as it is on disk:
    [(severity, line, column, message, source)]. Waits for the server's
    report on this version of the file, up to wait seconds."""
    server = server_for(path, root)
    real = os.path.realpath(path)
    server.sync(real)
    if server.caps.get("diagnosticProvider"):
        # asked for (the newer way: TypeScript 7, rust-analyzer can do both)
        got = server.request("textDocument/diagnostic", {"textDocument": {"uri": uri(real)}},
                             timeout=max(wait, ASK_SECONDS)) or {}
        found = got.get("items") or []
    else:
        # sent by the server when it has looked (the older way, most servers)
        event = server.diag_seen.setdefault(real, threading.Event())
        if not event.wait(wait):
            raise Unavailable(f"{server.name} sent no report on it in {wait} s")
        found = server.diagnostics.get(real, [])
    out = []
    for d in found:
        start = (d.get("range") or {}).get("start") or {}
        out.append((SEVERITY.get(d.get("severity") or 1, "error"), int(start.get("line", 0)),
                    int(start.get("character", 0)), " ".join(str(d.get("message", "")).split()),
                    d.get("source") or ""))
    return sorted(out, key=lambda d: (d[0] != "error", d[1]))
