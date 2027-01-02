"""First-time setup: the connections page, shown when no model server answers.

The agent needs a model server (llama.cpp, LM Studio, Ollama, vLLM: anything
that speaks the OpenAI API) and can use a speech server (kokoro-reader).
Started with --web (the app, ./start_web.sh), launch.py opens this page
instead of quitting. Two steps:

1. Model server (required): on this computer (each kind is checked on its
   usual port, live) or on another computer (an address, and a key when it
   wants one). The first one that answers with a model is used; another one
   that answers can be picked instead.
2. Speech server (optional): this computer (port 8899), another computer,
   or none (replies as text only).

3. About you (a fresh install only: agent.json has no "user" block yet):
   what the agent calls you, nicknames, pronouns, and what you mostly want
   it for (a preset). The same questions core/firstrun.py asks in the chat,
   on a page instead; answered here, the chat doesn't ask them again.

Then Start. The page doesn't run off on its own the moment a model server
answers: step 2 would vanish before anyone saw it.

What's chosen is saved in config.json (llm and tts sections; an API key goes
in ~/.config/luna/llm.json, outside the repo), so next time the agent
starts straight away and this page doesn't show. It doesn't install or start
any server itself (that was "Set it up for me", taken out 2026-12-17: the
harness connects to servers people run, it doesn't set them up).
Standard library only, like launch.py.

    python web/connect.py      the page on its own (prints its address)
"""
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CONFIG = os.path.join(ROOT, "config.json")
EXAMPLE = os.path.join(ROOT, "config.example.json")
_USER_DIR = (os.path.abspath(os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "luna"))
             if os.name == "nt" else os.path.abspath(os.path.expanduser("~/.config/luna")))
KEYS = os.path.join(_USER_DIR, "llm.json")
LLAMA_KEY = os.path.join(ROOT, "server", "llama", ".api_key")
LOOK_EVERY = 2.0
# Her folder, as config/base.py works it out (the desktop app keeps it in Documents/Luna)
AGENT_DIR = os.path.abspath(os.path.expanduser(os.environ.get("LUNA_AGENT_DIR") or os.path.join(ROOT, "agent")))
AGENT_FILE = os.path.join(AGENT_DIR, "agent.json")
# the About you page was answered (and the preset picked, if any): core/firstrun.py
# finishes the setup from it when the agent starts (starter tools off, the preset)
FIRST_SETUP = os.path.join(AGENT_DIR, ".first_setup")
PRESETS = ("assistant", "companion", "streamer")
# While the page is up, its address is here: the app's setup window
# (app/bootstrap.py) reads it to know she's waiting on this, not stuck.
SHOWING = os.path.join((os.environ.get("LOCALAPPDATA") if os.name == "nt" else
                        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"))
                       or os.path.expanduser("~"), "ai-voice", "connect.url")
WINDOW = (720, 860)

# Where a model server on this computer usually is: (what, base address).
# llama.cpp first: it's the one recommended.
LOCAL = (("llama.cpp", "http://127.0.0.1:8080"), ("LM Studio", "http://localhost:1234"),
         ("Ollama", "http://localhost:11434"), ("vLLM", "http://localhost:8000"))
SPEECH_LOCAL = "http://127.0.0.1:8899"          # kokoro-reader's usual address
SPEECH_LOCAL_OPENAI = "http://127.0.0.1:8880"   # Kokoro-FastAPI's, the usual OpenAI-speech server
SPEECH_PROTOCOLS = ("kokoro", "openai")         # tts.provider: Luna's own, or the OpenAI speech API


# ---------------------------------------------------------------------------
# config.json and the key file
# ---------------------------------------------------------------------------
def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def llm_settings():
    return (_read(CONFIG) or _read(EXAMPLE)).get("llm") or {}


def saved_key():
    return str(_read(KEYS).get("api_key") or "").strip()


def llama_key():
    """The key server/llama/start.sh made for llama.cpp on this computer."""
    try:
        with open(LLAMA_KEY, encoding="utf-8") as f:
            return next((l.strip() for l in f if l.strip() and not l.startswith("#")), "")
    except OSError:
        return ""


_saving = threading.Lock()      # the look-around and the page's Connect can both find one at once


def save(found, key=""):
    """Point her at what was found: llm.backend and its address in
    config.json (her other settings left as they are), the key outside it."""
    with _saving:
        _save(found, key)


def _save(found, key):
    cfg = _read(CONFIG) if os.path.exists(CONFIG) else _read(EXAMPLE)
    llm = cfg.setdefault("llm", {})
    if not isinstance(llm, dict):
        llm = cfg["llm"] = {}
    chat = found["base"] + "/v1/chat/completions"
    backend, field = ("llama", "llama_url") if found["kind"] == "llama.cpp" else ("lmstudio", "lmstudio_url")
    wanted = str(llm.get("backend", "auto")).lower()
    already = base_of(llm.get(field)) == found["base"] and (wanted == "auto" or wanted.startswith(backend[:2]))
    if not already or not os.path.exists(CONFIG):       # what config.json says finds it already: left alone
        llm["backend"], llm[field] = backend, chat      # (LM Studio, or any other OpenAI-style server)
        tmp = CONFIG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, CONFIG)
    if key:
        keys = _read(KEYS)
        keys["api_key"] = key
        os.makedirs(os.path.dirname(KEYS), exist_ok=True)
        with open(KEYS, "w", encoding="utf-8") as f:
            json.dump(keys, f, indent=2)
        try:
            os.chmod(KEYS, 0o600)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# About you: agent.json's user block
# ---------------------------------------------------------------------------
def _agent():
    """agent.json, or None when it's there but can't be read (never written over then)."""
    if not os.path.exists(AGENT_FILE):
        return {}
    try:
        with open(AGENT_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def about_needed():
    """A fresh install: agent.json has no user block yet (core/firstrun.py's test)."""
    data = _agent()
    return data is not None and "user" not in data


def agent_name():
    data = _agent() or {}
    return " ".join(str(data.get("name") or "").split())[:40] or "Luna"


def _pronouns(text):
    """he/him, she/her, they/them, or three words of your own (xe/xem/xyr); '' for none."""
    low = " ".join(str(text or "").lower().split()).replace(" ", "")
    if low in ("", "skip", "-", "none"):
        return ""
    common = {"he": "he/him", "she": "she/her", "they": "they/them"}
    words = [w for w in low.split("/") if w]
    if words and words[0] in common and len(words) < 3:
        return common[words[0]]
    if len(words) >= 3 and all(w.isalpha() and len(w) <= 12 for w in words[:3]):
        return "/".join(words[:3])
    return ""


def save_about(body):
    """The About you page: name and pronouns to agent.json's user block,
    nicknames to user_preferences (everything else in the file kept), the
    preset for the agent to apply when it starts. skip: an empty user block,
    so nobody's asked again."""
    try:
        req = json.loads(body or b"{}")
    except ValueError:
        req = {}
    data = _agent()
    if data is None:
        return {"ok": False, "why": "agent.json can't be read. Fix it first; nothing was changed."}
    user = {}
    if not req.get("skip"):
        name = " ".join(str(req.get("name") or "").split())[:40].strip(" .!")
        pronouns = _pronouns(req.get("pronouns"))
        if name:
            user["name"] = name
        if pronouns:
            user["pronouns"] = pronouns
        nicks = [" ".join(n.split())[:30] for n in str(req.get("nicknames") or "").split(",")]
        nicks = [n for n in nicks if n][:8]
        if nicks:
            prefs = data.get("user_preferences") if isinstance(data.get("user_preferences"), dict) else {}
            prefs["nicknames"] = nicks
            data["user_preferences"] = prefs
    data["user"] = user
    try:
        os.makedirs(AGENT_DIR, exist_ok=True)
        tmp = AGENT_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, AGENT_FILE)
        preset = str(req.get("preset") or "").lower()
        with open(FIRST_SETUP, "w", encoding="utf-8") as f:
            f.write(preset if preset in PRESETS and not req.get("skip") else "")
    except OSError as e:
        return {"ok": False, "why": f"couldn't save: {e}"}
    with S.lock:
        S.about = False
        S.go = S.go or S.found is not None
    return {"ok": True}


# ---------------------------------------------------------------------------
# Looking for a server
# ---------------------------------------------------------------------------
def base_of(address, port_if_none=8080):
    """http://host:port from whatever was typed: "192.168.1.50:8080",
    "box", "http://box:1234/v1/chat/completions"... None if it isn't one.
    No port: llama.cpp's 8080 (the speech server's 8899 for that step)."""
    text = str(address or "").strip()
    if not text or any(c.isspace() for c in text):
        return None
    if "://" not in text:
        text = "http://" + text
    m = re.match(r"^(https?)://([^/:?#]+|\[[0-9a-fA-F:]+\])(?::(\d{1,5}))?(?:[/?#].*)?$", text)
    if not m:
        return None
    scheme, host, port = m.groups()
    if port and not 0 < int(port) < 65536:
        return None
    return f"{scheme}://{host}:{port or port_if_none}"


def _get(url, key="", timeout=3.0):
    """(status, parsed JSON or None). Status 0: nothing answered."""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            body = r.read(1 << 20)
            try:
                return r.status, json.loads(body or b"null")
            except ValueError:
                return r.status, None
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return 0, None


def probe(base, key="", timeout=3.0):
    """What answers at base: {"ok", "kind", "base", "model", "why", "needs_key"}.
    ok only with a model to talk to: a server with nothing loaded can't
    answer her yet."""
    out = {"ok": False, "kind": "", "base": base, "model": "", "why": "", "needs_key": False}
    status, data = _get(base + "/v1/models", key, timeout)
    if status in (401, 403):
        out.update(needs_key=True, why="it wants an API key" if not key else "it didn't take that key")
        return out
    if status != 200 or not isinstance(data, dict):
        out["why"] = "nothing answered there" if status == 0 else f"it answered {status}, not a model list"
        return out
    ids = [m.get("id", "") for m in data.get("data") or [] if isinstance(m, dict) and m.get("id")]
    # llama-server has /props (and wants its key there too); LM Studio has its own API
    if _get(base + "/props", key, timeout)[0] in (200, 401, 403):
        out["kind"] = "llama.cpp"
    elif _get(base + "/api/v0/models", key, timeout)[0] == 200:
        out["kind"] = "LM Studio"
    else:
        out["kind"] = "model server"
    if not ids:
        out["why"] = f"{out['kind']} is running, but no model is loaded yet"
        return out
    pinned = str(llm_settings().get("model") or "").strip()
    if pinned and pinned not in ids:
        # llm.model: she asks for that one or none (core/lmstudio.py), so another won't do
        out["why"] = f"{out['kind']} is running, but doesn't have {pinned} (llm.model in config.json)"
        return out
    out.update(ok=True, model=pinned or ids[0])
    return out


def key_for(what, base):
    """The key Luna herself would send there (config/server.py): for llama.cpp,
    llm.json's on another computer when it has one, else server/llama/.api_key
    (start.sh's, or one copied from the server); for anything else, llm.json's."""
    if what != "llama.cpp":
        return saved_key()
    local = re.match(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:|$)", base)
    return (not local and saved_key()) or llama_key()


def places():
    """Where to look, in order: config.json's addresses first, then this
    computer's usual ports. [(what, base, key)]"""
    llm, seen, out = llm_settings(), set(), []
    configured = [("llama.cpp", llm.get("llama_url")), ("LM Studio", llm.get("lmstudio_url"))]
    if str(llm.get("backend", "auto")).lower().startswith("lm"):
        configured.reverse()
    for what, url in configured + list(LOCAL):
        base = base_of(url) if url else None
        if base and base not in seen:
            seen.add(base)
            out.append((what, base, key_for(what, base)))
    return out


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------
def _configured_protocol():
    """tts.provider from config.json, when it's one this page offers."""
    try:
        cfg = _read(CONFIG) if os.path.exists(CONFIG) else {}
        p = str(((cfg.get("tts") or {}) if isinstance(cfg, dict) else {}).get("provider") or "kokoro")
    except Exception:
        p = "kokoro"
    return p if p in SPEECH_PROTOCOLS else "kokoro"


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.looking = []          # [{what, base, why, ok, model, local}] the last look round, every place
        self.found = None          # probe() of the model server in use
        self.speech = {"choice": "", "base": "", "ok": False, "why": "", "local_ok": False,
                       "protocol": _configured_protocol()}
        self.go = False            # Start pressed
        self.closed = False        # "Not now"
        self.start = None          # wait()'s start= (was for "Set it up for me"; kept so launch.py's call stands)
        self.server = None         # a server process launch.py should stop when the agent exits (none now)
        self.about = False         # the About you page still to come (a fresh install)

    def snapshot(self):
        with self.lock:
            return json.dumps({"looking": self.looking, "found": self.found, "os": sys.platform,
                               "speech": self.speech, "speech_local": SPEECH_LOCAL,
                               "speech_local_openai": SPEECH_LOCAL_OPENAI,
                               "about": self.about, "agent": agent_name()})


S = State()


def use(found, key=""):
    """Save it and show it on the page as the model server in use."""
    save(found, key)
    with S.lock:
        S.found = found


def _local(base):
    return bool(re.match(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:|$)", base))


def look_once():
    """Check every place once: config.json's addresses and this computer's
    usual ports. The first that answers with a model is used if none is yet
    (the page can switch to another). True once one is in use."""
    seen = []
    for what, base, key in places():
        p = probe(base, key, timeout=1.5)
        seen.append({"what": what, "base": base, "why": p["why"], "ok": p["ok"], "model": p["model"],
                     "kind": p["kind"], "local": _local(base)})
        with S.lock:
            first = p["ok"] and S.found is None
            if not p["ok"] and S.found and S.found.get("base") == base:
                S.found = None               # the one in use stopped answering: Start waits again
        if first:
            use(p)                           # a key found with it is already where it came from
    with S.lock:
        protocol = S.speech.get("protocol") or "kokoro"
    local_speech = probe_speech(SPEECH_LOCAL_OPENAI if protocol == "openai" else SPEECH_LOCAL,
                                timeout=1.0, protocol=protocol)["ok"]
    with S.lock:
        S.looking = seen
        S.speech["local_ok"] = local_speech
        return S.found is not None


def use_place(body):
    """The page picked one of the places looked at: {"base"}."""
    try:
        base = str(json.loads(body or b"{}").get("base") or "")
    except (ValueError, AttributeError):
        base = ""
    hit = next(((w, b, k) for w, b, k in places() if b == base), None)
    if not hit:
        return {"ok": False, "why": "that address isn't one of the ones checked"}
    p = probe(hit[1], hit[2])
    if p["ok"]:
        use(p)
    return p


# ---------------------------------------------------------------------------
# The speech server (kokoro-reader): optional
# ---------------------------------------------------------------------------
def _speaks_luna(base, timeout):
    """kokoro-reader and servers like it answer GET /health with {"ok": true}."""
    status, data = _get(base + "/health", timeout=timeout)
    return status, status == 200 and isinstance(data, dict) and bool(data.get("ok"))


def _speaks_openai(base, timeout):
    """A server speaking the OpenAI speech API lists its models (or, Kokoro-FastAPI,
    its voices) under /v1. A 401 counts: it's there, it wants a key."""
    root = base[:-3] if base.endswith("/v1") else base
    for path in ("/v1/models", "/v1/audio/voices"):
        status, _data = _get(root + path, timeout=timeout)
        if status in (200, 401):
            return status, True
        if status == 0:
            return 0, False
    return status, False


def probe_speech(base, timeout=3.0, protocol="kokoro"):
    """{"ok", "base", "why", "other"}: does a speech server answer there in this
    protocol? "other" names the protocol it speaks instead, when it's the other one."""
    mine, theirs = (_speaks_openai, _speaks_luna) if protocol == "openai" else (_speaks_luna, _speaks_openai)
    status, ok = mine(base, timeout)
    if ok:
        return {"ok": True, "base": base, "why": "", "other": ""}
    if status == 0:
        return {"ok": False, "base": base, "why": "no response", "other": ""}
    other = "kokoro" if protocol == "openai" else "openai"
    if theirs(base, timeout)[1]:
        said = "Luna's own protocol" if other == "kokoro" else "the OpenAI speech API"
        return {"ok": False, "base": base, "why": f"it speaks {said}: pick that protocol", "other": other}
    return {"ok": False, "base": base, "why": f"answered {status}, not a speech server", "other": ""}


def save_speech(choice, base="", protocol="kokoro"):
    """tts.url, tts.provider and tts.enabled in config.json: "none" switches
    speech off (replies as text only); the other two point it at base, in
    that protocol, and switch it on."""
    with _saving:
        cfg = _read(CONFIG) if os.path.exists(CONFIG) else _read(EXAMPLE)
        tts = cfg.setdefault("tts", {})
        if not isinstance(tts, dict):
            tts = cfg["tts"] = {}
        if choice == "none":
            tts["enabled"] = False
        else:
            tts["url"], tts["enabled"] = base, True
            tts["provider"] = protocol if protocol in SPEECH_PROTOCOLS else "kokoro"
        tmp = CONFIG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, CONFIG)


def set_speech(body):
    """The page's step 2: {"choice": "local" | "remote" | "none", "address",
    "protocol": "kokoro" | "openai"}."""
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    choice = str(data.get("choice") or "")
    protocol = str(data.get("protocol") or "kokoro")
    if protocol not in SPEECH_PROTOCOLS:
        protocol = "kokoro"
    with S.lock:
        S.speech["protocol"] = protocol     # the "found on this computer" check looks in this one from now
    if choice == "none":
        save_speech("none")
        out = {"ok": True, "base": "", "why": ""}
    elif choice in ("local", "remote"):
        local = SPEECH_LOCAL_OPENAI if protocol == "openai" else SPEECH_LOCAL
        base = local if choice == "local" else base_of(data.get("address"), int(local.rsplit(":", 1)[1]))
        if not base:
            return {"ok": False, "base": "", "why": "that doesn't look like an address, like 192.168.1.50:8899"}
        out = probe_speech(base, protocol=protocol)
        save_speech(choice, base, protocol)  # saved even when it doesn't answer yet: it may be started later
    else:
        return {"ok": False, "base": "", "why": "pick one"}
    with S.lock:
        S.speech.update(choice=choice, base=out["base"], ok=out["ok"], why=out["why"], protocol=protocol)
    return out


# "Set it up for me" (llama.cpp and a model installed and started from this
# page) taken out 2026-12-17: the harness connects to servers people run, it
# doesn't set them up. Kept, commented out, in case parts are wanted again.
# # ---------------------------------------------------------------------------
# # "Set it up for me": llama.cpp and a model on this computer
# # ---------------------------------------------------------------------------
# def can_setup():
#     """llama.cpp's ready-made releases and server/llama/start.sh cover Linux and
#     macOS; on Windows it's LM Studio for now."""
#     return sys.platform.startswith("linux") or sys.platform == "darwin"
#
#
# def _local_env_model():
#     """The model server/llama/server.local.env points at, when that file is there."""
#     try:
#         with open(os.path.join(ROOT, "server", "llama", "server.local.env"), encoding="utf-8") as f:
#             for line in f:
#                 m = re.match(r'\s*MODEL\s*=\s*"?([^"\n]*)"?', line)
#                 if m:
#                     return m.group(1).strip()
#     except OSError:
#         pass
#     return ""
#
#
# def llama_ready():
#     """llama.cpp is here and a model for it was downloaded."""
#     server = os.path.join(ROOT, "server", "llama", "bin", "llama-server")
#     model = _local_env_model()
#     return os.path.exists(server) and bool(model) and os.path.exists(model)
#
#
# def _set(**kw):
#     with S.lock:
#         S.setup.update(kw)
#
#
# def run_setup(standard=False):
#     """The installer's model-server steps, unattended, fed to the page; then
#     point her at it and start it. Runs in a thread of its own."""
#     import subprocess
#
#     _set(state="running", step="Starting", line="", errors=[], log=[])
#     cmd = [sys.executable, "-u", os.path.join(ROOT, "installer", "install.py"), "--only", "llama", "--yes",
#            "--no-system", "--backend", "llama", "--prebuilt", "--model", "auto"] + (["--standard"] if standard else [])
#     env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", NO_COLOR="1")
#     env.pop("WT_SESSION", None)
#     try:
#         proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
#                                 stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
#     except OSError as e:
#         _set(state="failed", errors=[f"couldn't run the installer: {e}"])
#         return
#     with S.lock:
#         S.installer = proc
#     for raw in proc.stdout:
#         text = re.sub(r"\x1b\[[0-9;]*m", "", raw.rstrip("\r\n"))
#         with S.lock:
#             S.setup["log"].append(text)
#             stripped = text.strip()
#             if stripped.startswith("== "):
#                 if stripped[3:] != "Summary":
#                     S.setup["step"], S.setup["line"] = stripped[3:], ""
#             elif stripped.startswith("✗"):
#                 S.setup["errors"].append(stripped[1:].strip())
#             elif stripped.startswith("downloading "):
#                 S.setup["file"] = stripped.rsplit("/", 1)[-1]
#                 S.setup["line"] = f"downloading {S.setup['file']}"
#             elif re.match(r"\d+% of \d+ MB$", stripped) and S.setup.get("file"):
#                 S.setup["line"] = f"{S.setup['file']}: {stripped}"
#             elif stripped:
#                 S.setup["line"] = stripped.lstrip("✓! ").strip()
#     proc.wait()
#     with S.lock:
#         S.installer = None
#         elsewhere = S.found is not None
#     if elsewhere:
#         # she found another server meanwhile (LM Studio switched on, an address typed): that one stands
#         _set(state="done")
#         return
#     if proc.returncode != 0 or not llama_ready():
#         with S.lock:
#             if not S.setup["errors"]:
#                 S.setup["errors"].append("it didn't finish - the details below say why")
#             S.setup["state"] = "failed"
#         return
#     save({"kind": "llama.cpp", "base": "http://127.0.0.1:8080"})
#     _set(state="starting", step="Starting the model", line="loading it onto the graphics card...")
#     started = S.start() if S.start else None
#     with S.lock:
#         S.server = started
#         if started is None:
#             S.setup.update(state="failed", errors=["it's set up, but llama.cpp didn't start: "
#                                                    "server/llama/server.log says why"])
#         else:
#             S.setup["state"] = "done"


def try_address(body):
    """The page's Connect button: {"address", "key"}."""
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = {}
    base = base_of(data.get("address"))
    if not base:
        return {"ok": False, "why": "that doesn't look like an address - something like 192.168.1.50:8080"}
    key = str(data.get("key") or "").strip()
    if key:
        p = probe(base, key)
    else:
        # nothing typed: the keys she already has, llm.json's then server/llama/.api_key
        for known in dict.fromkeys(k for k in (saved_key(), llama_key(), "") if k is not None):
            p = probe(base, known)
            if not p["needs_key"]:
                break
    if p["ok"]:
        use(p, key)
    return p


class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _ours(self):
        """Only this page, from this computer (the same rule as her other pages)."""
        here = f"127.0.0.1:{self.server.server_address[1]}"
        origin = self.headers.get("Origin")
        return self.headers.get("Host") == here and (origin is None or origin.split("://", 1)[-1] == here)

    def do_GET(self):
        if not self._ours():
            return self._send(403, "{}")
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "connect.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif path == "/logo.png":
            with open(os.path.join(HERE, "luna-logo.png"), "rb") as f:
                self._send(200, f.read(), "image/png")
        elif path == "/status":
            self._send(200, S.snapshot())
        else:
            self._send(404, "{}")

    def do_POST(self):
        if not self._ours():
            return self._send(403, "{}")
        body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1 << 16))
        if self.path == "/try":
            self._send(200, json.dumps(try_address(body)))
        elif self.path == "/use":
            self._send(200, json.dumps(use_place(body)))
        elif self.path == "/speech":
            self._send(200, json.dumps(set_speech(body)))
        elif self.path == "/about":
            self._send(200, json.dumps(save_about(body)))
        elif self.path == "/start":
            with S.lock:
                ready = S.found is not None
                S.go = S.go or (ready and not S.about)      # a fresh install answers About you first
            self._send(200, json.dumps({"ok": ready}))
        elif self.path == "/close":
            with S.lock:
                S.closed = True
            self._send(200, "{}")
        else:
            self._send(404, "{}")


def _open(url):
    """The page in a window of its own, like her chat (web/portrait_window.py)."""
    sys.path.insert(0, ROOT)
    try:
        from web import portrait_window

        cmd = portrait_window.command(url, *WINDOW, profile="luna-connect")
    except Exception:
        cmd = None
    if cmd:
        import subprocess

        try:
            return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL,
                                    **({"creationflags": 0x08000000} if os.name == "nt"
                                       else {"start_new_session": True}))
        except OSError:
            pass
    import webbrowser

    webbrowser.open(url)
    return None


def wait(show=True, say=print, start=None):
    """Show the page until Start. True: a model server is connected
    (config.json says where), go on and start the agent. False: "Not now", or
    the window closed with none connected. A model server already answering
    when this is called: True at once, no page. start: kept for launch.py's
    call; nothing here starts a server any more. A fresh install shows the
    page anyway, for About you, with the server already connected."""
    S.start = start
    S.about = about_needed()
    if look_once() and not S.about:
        return True
    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    window = _open(url) if show else None
    opened = time.monotonic()
    say(f"First start - the setup page is open ({url})." if S.found else
        f"No model server answering - the connections page is open ({url}).")
    try:
        os.makedirs(os.path.dirname(SHOWING), exist_ok=True)
        with open(SHOWING, "w", encoding="utf-8") as f:
            f.write(url)
    except OSError:
        pass
    try:
        while True:
            look_once()
            with S.lock:
                go, closed, found = S.go, S.closed, S.found is not None
            if go:
                time.sleep(1.5)                     # long enough for the page to say it's starting
                return True
            if closed:
                return False
            if window is not None and window.poll() is not None:
                if time.monotonic() - opened < 5:
                    window = None                   # handed to a browser already open: it's a tab now
                else:
                    return found                    # closed: connected counts as Start, else "Not now"
            time.sleep(LOOK_EVERY)
    finally:
        if window is not None and window.poll() is None:
            window.terminate()
        server.shutdown()
        server.server_close()
        try:
            os.remove(SHOWING)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(0 if wait(show="--no-window" not in sys.argv) else 1)
