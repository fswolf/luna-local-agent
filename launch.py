"""Start Luna - and the servers she needs first, if they aren't up.

    ./start.sh   /   luna   /   luna.cmd   (they all end up here)

Any arguments are passed on to main.py. Before her:

- the model server: server/llama/start.sh, when llama.cpp is built here and
  neither it nor LM Studio is answering. It picks server.env, or
  server.mac.env on a Mac, by itself. Off with "llm": {"autostart":
  false}, or llm.backend "lmstudio".
- the voice server, if the installer set one up.

With --web (her window, the Luna app) and no model server answering, her
window asks where one is first (web/connect.py), instead of her quitting.

Each is started only if it isn't already answering, and stopped again
when she exits - one that was already running before is left alone.

Your settings are config.json, which is yours and never in git: the
first start makes it from config.example.json, the shipped defaults.

First it checks that every package in installer/requirements.txt is
installed - after a pull, a new one often isn't - and offers to install
what's missing, instead of her stopping with a traceback.

    ./start.sh --check    check packages and servers, say what's missing, exit
    ./start.sh --update   install missing packages, then check (update.sh runs this)
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
WIN = os.name == "nt"
USER_DIR = (os.path.abspath(os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "luna"))
            if WIN else os.path.abspath(os.path.expanduser("~/.config/luna")))


def up(url):
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return r.status < 500
    except Exception:
        return False


def state():
    try:
        with open(os.path.join(ROOT, "install.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def log_dir():
    base = os.environ.get("LOCALAPPDATA") if WIN else os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))
    path = os.path.join(base or os.path.expanduser("~"), "ai-voice")
    os.makedirs(path, exist_ok=True)
    return path


LLAMA_DIR = os.path.join(ROOT, "server", "llama")


CONFIG = os.path.join(ROOT, "config.json")
EXAMPLE = os.path.join(ROOT, "config.example.json")


def move_old_llama(old=None, new=None):
    """The model server's folder moved from llama/ to server/llama/ (2026-11-19).
    git moves its scripts; what's yours there (the llama.cpp build, the bin
    link, models, logs, the key, server.local.env, patches) is moved across
    once, here. Nothing already in server/llama/ is overwritten. Returns what
    was moved."""
    import filecmp
    import shutil

    old = old or os.path.join(ROOT, "llama")
    new = new or LLAMA_DIR
    if not os.path.isdir(old) or os.path.islink(old):
        return []
    os.makedirs(new, exist_ok=True)
    moved = []
    for name in sorted(os.listdir(old)):
        src, dst = os.path.join(old, name), os.path.join(new, name)
        if os.path.lexists(dst):
            # the same script git (or a copy) already put in server/llama/: the old one can go
            if os.path.isfile(src) and not os.path.islink(src) and os.path.isfile(dst) and filecmp.cmp(src, dst, shallow=False):
                os.remove(src)
            continue
        try:
            shutil.move(src, dst)         # the bin link is relative, so it still points at the build
            moved.append(name)
        except OSError as e:
            print(f"Couldn't move llama/{name} to server/llama/: {e}")
    try:
        os.rmdir(old)                     # only when nothing's left
    except OSError:
        if moved:
            print("Some files stayed in llama/ (server/llama/ has a different copy of each): look them over, then delete llama/.")
    return moved


def seed_config():
    """config.json is yours and stays out of git; a fresh clone (or an
    update that took the old tracked copy away) gets the shipped defaults.
    Never overwrites one that's there. True if it made one."""
    if os.path.exists(CONFIG) or not os.path.exists(EXAMPLE):
        return False
    import shutil

    shutil.copyfile(EXAMPLE, CONFIG)
    return True


def settings():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            found = json.load(f)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def llm_settings():
    return settings().get("llm", {}) or {}


def tts_url():
    """Where her voice is: config.json's tts.url (a kokoro-reader on another
    machine counts), else what the installer set up, else this machine."""
    url = (settings().get("tts") or {}).get("url") or state().get("voice", {}).get("url")
    return str(url or "http://127.0.0.1:8899").rstrip("/")


def _provider():
    return str((settings().get("tts") or {}).get("provider") or "").strip().lower()


def eleven():
    """Her voice comes from ElevenLabs: no speech server to start or check."""
    return _provider() == "elevenlabs"


def openai_speech():
    """Her voice comes from a server speaking the OpenAI speech API at tts.url
    (voice/openai_speech.py): not the bundled kokoro-reader, so that isn't started."""
    return _provider() == "openai"


def voice_up(url):
    """Is her speech server answering? Luna's own protocol has /health; one
    speaking the OpenAI speech API lists its models under /v1 instead."""
    if openai_speech():
        root = url[:-3] if url.endswith("/v1") else url
        return any(_speech_answers(root + path) for path in ("/v1/models", "/v1/audio/voices", "/health"))
    return up(url + "/health")


def _speech_answers(url):
    """up(), but a speech server that wants a key (401) is answering too."""
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return r.status < 500
    except urllib.error.HTTPError as e:
        return e.code == 401
    except Exception:
        return False


def _here(url):
    from urllib.parse import urlparse

    return (urlparse(url).hostname or "") in ("127.0.0.1", "localhost", "::1")


def model_up():
    """Is a model server answering - at the addresses in config.json,
    so a server on another machine counts too."""
    llm = llm_settings()
    llama = str(llm.get("llama_url") or "http://127.0.0.1:8080/v1/chat/completions").split("/v1/")[0]
    studio = str(llm.get("lmstudio_url") or "http://localhost:1234/v1/chat/completions").split("/v1/")[0]
    return up(llama + "/health") or up(studio + "/v1/models")


def start_llama(s):
    """server/llama/start.sh in the background (its embedding and reranker
    servers too), in its own process group so one signal stops all of
    them. Returns the process, or None if it wasn't ours to start."""
    llm = llm_settings()
    backend = str(llm.get("backend", "auto")).lower()
    if WIN or llm.get("autostart", True) is False or backend.startswith("lm") or s.get("backend") == "lmstudio":
        return None
    script = os.path.join(LLAMA_DIR, "start.sh")
    if model_up() or not os.path.exists(script) or not os.access(os.path.join(LLAMA_DIR, "bin", "llama-server"), os.X_OK):
        return None

    log_path = os.path.join(LLAMA_DIR, "server.log")
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(["bash", script], cwd=LLAMA_DIR, stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, start_new_session=True)
    print("Starting the model (llama.cpp)", end="", flush=True)
    for _ in range(600):           # a big model from a slow disk can take a few minutes
        if proc.poll() is not None:
            print(f" it stopped - last lines of server/llama/server.log:")
            try:
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    print("  " + "\n  ".join(f.read().splitlines()[-8:]))
            except OSError:
                pass
            return None
        if up("http://127.0.0.1:8080/health"):   # 503 while loading, 200 when ready
            print(" ready.")
            return proc
        time.sleep(0.5)
        if _ % 4 == 0:
            print(".", end="", flush=True)
    print(" still loading - see server/llama/server.log.")
    return proc


def stop_group(proc):
    """Stop a process and everything it started (server/llama/start.sh's side servers)."""
    if not proc or proc.poll() is not None:
        return
    try:
        if WIN:
            proc.terminate()
        else:
            import signal
            os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(8)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def start_voice(v):
    """kokoro-reader in the background. Returns the process, or None."""
    port = int(v.get("port", 8899))
    if up(f"http://127.0.0.1:{port}/health"):
        return None
    if not (os.path.exists(v.get("python", "")) and os.path.exists(v.get("server", ""))):
        print("The voice server isn't where the installer left it - run the installer again.", file=sys.stderr)
        return None
    # Always passed, "cpu" included: the server's own default is "auto",
    # which picks the GPU - and on Apple silicon that's the device the
    # installer deliberately steered away from.
    env = dict(os.environ, KOKORO_HOST="127.0.0.1", KOKORO_PORT=str(port),
               KOKORO_DEVICE=v.get("device", "cpu"))
    log = open(os.path.join(log_dir(), "kokoro.log"), "a", encoding="utf-8")
    flags = subprocess.CREATE_NO_WINDOW if WIN else 0
    proc = subprocess.Popen([v["python"], v["server"]], cwd=os.path.dirname(v["server"]), env=env,
                            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=flags)
    print("Starting the voice...", end="", flush=True)
    for _ in range(40):            # the model loads on the first start - give it a moment
        if proc.poll() is not None:
            print(f" it stopped - see {log.name}")
            return None
        if up(f"http://127.0.0.1:{port}/health"):
            print(" ready.")
            return proc
        time.sleep(0.5)
        print(".", end="", flush=True)
    print(" still loading (first start downloads the model) - Luna finds it when it's up.")
    return proc


# ---------------------------------------------------------------------------
# Packages: what installer/requirements.txt asks for, against what's installed
# ---------------------------------------------------------------------------
REQUIREMENTS = os.path.join(ROOT, "installer", "requirements.txt")


def _marker_ok(marker):
    """The one kind of environment marker requirements.txt uses:
    sys_platform == / != "linux". Anything else counts as wanted."""
    m = re.fullmatch(r"\s*sys_platform\s*(==|!=)\s*[\"']([^\"']+)[\"']\s*", marker)
    return True if not m else (sys.platform == m.group(2)) == (m.group(1) == "==")


def wanted_packages():
    names = []
    try:
        with open(REQUIREMENTS, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return names
    for line in lines:
        spec, _, marker = line.split("#")[0].partition(";")
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9_.\-]*)", spec)
        if m and (not marker.strip() or _marker_ok(marker)):
            names.append(m.group(1))
    return names


def missing_packages(py):
    """The wanted packages Luna's Python doesn't have (pip names), or
    None if that Python couldn't be asked."""
    names = wanted_packages()
    probe = ("import json,sys\nfrom importlib import metadata\nout=[]\n"
             "for n in sys.argv[1:]:\n    try: metadata.version(n)\n"
             "    except metadata.PackageNotFoundError: out.append(n)\nprint(json.dumps(out))")
    try:
        r = subprocess.run([py, "-c", probe, *names], capture_output=True, text=True, timeout=30)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return None


def install_packages(py):
    """pip install -r installer/requirements.txt into Luna's Python."""
    print("Installing what's missing...", flush=True)
    return subprocess.call([py, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                            "-r", REQUIREMENTS]) == 0


def ensure_packages(py, ask=True):
    """Say plainly what's missing and offer to install it. True when
    nothing is missing (any more)."""
    missing = missing_packages(py)
    seen = os.path.join(log_dir(), "packages-missing.txt")
    if not missing:
        if os.path.exists(seen):
            os.remove(seen)
        return True
    key = ",".join(sorted(missing))
    try:
        with open(seen, encoding="utf-8") as f:
            asked_before = f.read().strip() == key
    except OSError:
        asked_before = False
    if ask and asked_before:
        # Already offered (declined, or it wouldn't install): one line, not a question every start.
        print(f"Still missing: {', '.join(missing)} - ./start.sh --check says more.")
        return False
    print(f"Luna needs Python packages that aren't installed (new in an update?): {', '.join(missing)}")
    if ask and not (sys.stdin.isatty() and input("Install them now? [Y/n] ").strip().lower() in ("", "y", "yes")):
        print(f"  To install them later: ./update.sh   (or: {py} -m pip install -r installer/requirements.txt)")
    elif install_packages(py) and not missing_packages(py):
        print("Installed.")
        return ensure_packages(py, ask)          # clears the note
    else:
        print("Some didn't install - the lines above say why. The installer can repair it: ./installer/install.sh")
    with open(seen, "w", encoding="utf-8") as f:
        f.write(key)
    return False


# ---------------------------------------------------------------------------
# --check: everything she needs, in plain words, with the fix for each
# ---------------------------------------------------------------------------
def check(py):
    good, lines = True, []

    def line(ok, text, fix=""):
        nonlocal good
        good = good and ok
        lines.append(("  ✓ " if ok else "  ✗ ") + text + ("" if ok or not fix else f"\n      → {fix}"))

    missing = missing_packages(py)
    if missing is None:
        line(False, f"Luna's Python ({py}) didn't answer", "run the installer: ./installer/install.sh")
    else:
        line(not missing, "Python packages" + (f": missing {', '.join(missing)}" if missing else ""),
             "./update.sh  (or: ./start.sh --update)")

    if model_up():
        line(True, "a model server is answering")
    elif os.access(os.path.join(LLAMA_DIR, "bin", "llama-server"), os.X_OK):
        line(True, "no model server running yet - ./start.sh starts llama.cpp")
    else:
        line(False, "no model server answering (llama.cpp :8080 or LM Studio :1234)",
             "open LM Studio's Local Server, or build llama.cpp: bash server/llama/install.sh")

    v = state().get("voice", {})
    url = tts_url()
    if eleven():
        key = os.environ.get("ELEVENLABS_API_KEY") or os.path.exists(os.path.join(USER_DIR, "elevenlabs.json"))
        line(bool(key), "the voice comes from ElevenLabs",
             "put {\"api_key\": \"...\"} in ~/.config/luna/elevenlabs.json")
    elif openai_speech():
        line(voice_up(url), f"voice server (OpenAI speech API) at {url}",
             "start that server, or set tts.url in config.json")
    elif v.get("mode") == "managed" and _here(url):
        ready = os.path.exists(v.get("python", "")) and os.path.exists(v.get("server", ""))
        line(ready, "the voice server is installed - ./start.sh starts it" if ready else
             "the voice server isn't where the installer left it", "run the installer again: ./installer/install.sh")
    elif v.get("mode") == "none":
        line(True, "no voice server set up - Luna will be text-only")
    else:
        line(up(url + "/health"), f"voice server at {url}",
             "start kokoro-reader there, or set tts.url in config.json" if not _here(url)
             else "start kokoro-reader, or run the installer to set one up")

    print("Luna's check:\n" + "\n".join(lines))
    print("All good - ./start.sh" if good else "Fix the ✗ lines above, then ./start.sh")
    return good


def python():
    """The venv's Python: the one the installer made, else whichever runs this."""
    s = state()
    py = s.get("venv_python")
    if py and os.path.exists(py):
        return py
    for cand in (os.environ.get("VIRTUAL_ENV"), os.path.expanduser("~/luna-ai-venv"),
                 os.path.expanduser("~/ai-voice-venv"),
                 os.path.join(ROOT, "ai-voice-venv"), os.path.join(ROOT, "venv"), os.path.join(ROOT, ".venv")):
        if cand:
            p = os.path.join(cand, "Scripts", "python.exe") if WIN else os.path.join(cand, "bin", "python")
            if os.path.exists(p):
                return p
    return sys.executable


def monitor_url():
    try:
        port = int((settings().get("monitor") or {}).get("port", 8792))
    except (TypeError, ValueError):
        port = 8792
    return f"http://127.0.0.1:{port}"


def detach(args):
    """--web: start her again in a session of her own, with her output in a
    log, and come straight back, so this terminal can close. /quit on the
    page (or Quit on her tray icon) quits her, and so does closing her window
    when there's no tray icon; --here keeps her on this terminal.
    Already running: open her window instead of a second Luna."""
    if _answers(monitor_url() + "/chat/state"):
        if _ask_her_to_open():
            print("Luna's already running - opened its window.")
            return 0
        sys.path.insert(0, ROOT)
        from web import portrait_window

        cmd = portrait_window.command(monitor_url() + "/chat/", 900, 980, profile="luna-chat")
        if cmd:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, **_own_session())
        else:
            portrait_window.quiet_open(monitor_url() + "/chat/")
        print("Luna's already running - opened its window.")
        return 0
    log = os.path.join(log_dir(), "web.log")
    with open(log, "a", encoding="utf-8") as out:
        out.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} ./start.sh {' '.join(args)} ===\n")
        out.flush()
        subprocess.Popen([sys.executable, os.path.abspath(__file__), *args], cwd=ROOT,
                         env=dict(os.environ, LUNA_DETACHED="1"), stdin=subprocess.DEVNULL,
                         stdout=out, stderr=subprocess.STDOUT, **_own_session())
    print("Luna's starting on its own - its window opens in a moment, and this terminal can close.")
    print(f"Quit Luna from its tray icon or with /quit (with no tray icon, closing its window does). "
          f"Output: {log}")
    return 0


def _ask_her_to_open():
    """She opens her own window (the tray's Open app), so it's one of hers and
    closes when she quits. False if she couldn't be asked (an older Luna)."""
    try:
        request = urllib.request.Request(monitor_url() + "/chat/tray", data=b'{"action": "chat"}',
                                         headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def connected():
    """--web: a model to talk to, or her window asks where one is
    (web/connect.py) and saves what it finds. (found, process): found False
    is "Not now", or the window closed, and she doesn't start; process is
    the llama.cpp its "Set it up for me" started here, stopped when she exits."""
    sys.path.insert(0, ROOT)
    from web import connect

    found = connect.wait(say=lambda line: print(line, flush=True), start=lambda: start_llama(state()))
    return found, connect.S.server


def _answers(url):
    """Her chat page is up (a 200, not just something on the port)."""
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def _own_session():
    """Popen arguments for a process that outlives this terminal."""
    if WIN:
        return {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def main():
    args = sys.argv[1:]
    moved = move_old_llama()
    if moved:
        print("Moved your model server files from llama/ to server/llama/: " + ", ".join(moved))
    if seed_config():
        print("Made config.json from config.example.json - your settings live there, outside git.")
    py = python()
    if "--check" in args:
        sys.exit(0 if check(py) else 1)
    if "--update" in args:
        ensure_packages(py, ask=False)
        print()
        sys.exit(0 if check(py) else 1)

    detached = bool(os.environ.get("LUNA_DETACHED"))
    if not detached:
        ensure_packages(py)              # may ask, so before she goes off on her own
    if "--web" in args and "--here" not in args and not detached:
        sys.exit(detach(args))
    s = state()
    llama = start_llama(s)
    if "--web" in args:
        found, started = connected()
        llama = llama or started
        if not found:
            stop_group(llama)
            sys.exit(0)
    voice = None
    v = s.get("voice", {})
    url = tts_url()
    # a voice on another machine, from ElevenLabs or from an OpenAI-speech server needs nothing started here
    if v.get("mode") == "managed" and _here(url) and not eleven() and not openai_speech():
        voice = start_voice(v)

    warnings = []
    if not model_up():
        warnings.append("No model server - open LM Studio's Local Server, or run server/llama/start.sh.")
    if not eleven() and (openai_speech() or not (v.get("mode") == "managed" and _here(url))) \
            and v.get("mode") != "none" and not voice_up(url):
        warnings.append(f"No voice server at {url} - Luna starts text-only.")
    if warnings:
        print("Starting anyway:\n  " + "\n  ".join(warnings), file=sys.stderr)

    try:
        code = subprocess.call([py, os.path.join(ROOT, "main.py"), *args], cwd=ROOT)
    except KeyboardInterrupt:
        code = 130
    finally:
        if voice and voice.poll() is None:
            voice.terminate()
            try:
                voice.wait(5)
            except subprocess.TimeoutExpired:
                voice.kill()
        stop_group(llama)
    sys.exit(code)


if __name__ == "__main__":
    main()
