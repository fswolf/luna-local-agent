"""Reading and writing your files - with you in the loop for the writing.

"Luna, write me a bash script in ~/scripts that backs up my configs"
should just work, and it can't be allowed to just work: a 9B model
given a write tool will, sooner or later, write the wrong thing to the
wrong place with total confidence. So the split is:

  * Reads are free (list_files, read_file) - under your home, minus a
    deny list of places nothing should ever paste into a prompt - until
    the turn has read outside content (a web page, an MCP result).
    From then on they ask, because the next "read ~/x" may be the
    page talking.
  * Writes ask (write_file, edit_file). Every one pops the approval
    window in the TUI with the path, what's about to happen, and the
    full content or a diff. You answer on the keyboard. No answer in
    time is a no.

The deny list is not negotiable by the model or by the popup: keys,
credentials, shell startup files. There is no version of "she edits my
.bashrc" that ends well, and a popup you'd approve on reflex is not a
safeguard.

None of these tools are in chatroom.TOOL_CEILING, so a stream-chat turn
can't reach them at all - the containment there is by omission, not
instruction, and this module doesn't change that.
"""
import difflib
import json
import os
import re
import shutil
import stat
import subprocess

import config
from core import logbook
from core import turnctx

from . import tool

HOME = os.path.expanduser("~")

# Places a model must never read or write, however nicely it asks. Read
# matters as much as write here: a read puts the file's contents into
# the prompt, and from there into history, the transcript, and the log.
# Matched without regard to case, so the macOS and Windows spellings
# are caught too.
_DENY_DIRS = (
    # keys and cloud logins
    ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".terraform.d",
    ".config/gh", ".config/hub", ".config/gcloud", ".config/git", ".config/op",
    ".config/rclone", ".config/doctl", ".pki",
    ".config/ai-voice",          # pomf.json and friends
    ".claude", ".codex", ".copilot", ".config/github-copilot",
    # passwords, keyrings, wallets
    ".local/share/keyrings", ".password-store", ".config/keepassxc",
    ".config/Exodus", ".electrum", ".bitcoin", ".ethereum",
    "Nano",                      # the Nano (XNO) node: wallets.ldb
    # browsers, mail and chat apps: cookies are logins
    ".mozilla", ".thunderbird", ".config/google-chrome", ".config/chromium",
    ".config/BraveSoftware", ".config/microsoft-edge", ".config/vivaldi", ".config/opera",
    ".config/discord", ".config/Signal", ".config/Slack", ".config/Element",
    ".var/app/org.mozilla.firefox", ".var/app/com.google.Chrome",
    ".var/app/com.brave.Browser", ".var/app/org.chromium.Chromium",
    ".var/app/com.discordapp.Discord", ".var/app/org.signal.Signal",
    "snap/firefox", "snap/chromium", "snap/discord", "snap/signal-desktop",
    # macOS
    "Library/Keychains", "Library/Cookies", "Library/Messages", "Library/Mail",
    "Library/Application Support/Google/Chrome", "Library/Application Support/BraveSoftware",
    "Library/Application Support/Firefox", "Library/Application Support/discord",
    "Library/Application Support/Signal", "Library/Application Support/Exodus",
    "Library/Nano",
    # Windows
    "AppData/Roaming/Mozilla", "AppData/Local/Google/Chrome", "AppData/Local/BraveSoftware",
    "AppData/Local/Microsoft/Edge", "AppData/Roaming/discord", "AppData/Roaming/Signal",
    "AppData/Roaming/Exodus", "AppData/Roaming/Microsoft/Credentials",
    "AppData/Local/Nano",
    "AppData/Local/Microsoft/Credentials", "AppData/Roaming/Microsoft/Protect",
)
_DENY_PATHS = (".cargo/credentials", ".cargo/credentials.toml")
_DENY_FILES = (
    # shell startup: a write here runs on every new terminal
    ".bashrc", ".zshrc", ".profile", ".bash_profile", ".bash_login", ".bash_logout",
    ".zshenv", ".zprofile", ".zlogin", ".zlogout", ".xprofile", ".xinitrc",
    ".xsession", ".xsessionrc", ".pam_environment", ".gitconfig",
    # histories and credentials
    ".bash_history", ".zsh_history", ".netrc", ".git-credentials", ".pgpass",
    ".npmrc", ".pypirc", ".vault-token", ".envrc",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "id_ecdsa_sk", "id_ed25519_sk",
)
_DENY_SUFFIXES = (".key", ".pem", ".p12", ".pfx", ".kdbx", ".kdb", ".gpg", ".asc",
                  ".ppk", ".jks", ".keystore", ".age", ".ovpn", "_history")
# .env, .env.local, .env.production ...; anything named for a credential,
# token or secret. Tokens and secrets as whole words, so tokenizer.json
# next to a model is still readable.
_DENY_NAMES = re.compile(r"^\.env($|\.)|credential|(^|[._-])(tokens?|secrets?)([._-]|$)",
                         re.IGNORECASE)

MAX_READ_BYTES = 200 * 1024
MAX_PROMPT_CHARS = 12000  # what read_file hands back; the rest is a note
MAX_RANGED_BYTES = 32 * 1024 * 1024   # a file read a range of lines at a time (a kept command output, a log)
MAX_WRITE_BYTES = 512 * 1024
# The biggest existing file write_file/edit_file will open to show a diff.
# A multi-GB log was read whole, then difflib ran on it and the turn hung.
MAX_EDIT_BYTES = 2 * 1024 * 1024


class Refused(Exception):
    """A path or an operation the policy won't allow, with the reason."""


# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------
def _relative_to():
    """Where a relative path starts: a work step's project folder, else the folder Luna runs in."""
    from mind import workspace

    return workspace.current() or os.getcwd()


def resolve(path):
    """Expand ~ and relative pieces; refuse anything the policy forbids.

    A relative path is from the project's folder in a project's work step
    (tests/pages.json there is that project's); anywhere else it's from
    the folder Luna runs in, as it always was. A step asking for
    tests/pages.json used to get ~/ai-voice/tests/pages.json and went
    searching Luna's own code.

    Returns the absolute path. Raises Refused with a reason a model can
    relay to the user without inventing one.
    """
    raw = str(path or "").strip()

    if not raw:
        raise Refused("no path given")

    full = os.path.realpath(os.path.join(_relative_to(), os.path.expanduser(raw)))

    if full != HOME and not full.startswith(HOME + os.sep):
        raise Refused(f"{raw} is outside your home folder ({HOME}) - "
                      "files can only be touched under it")

    rel = os.path.relpath(full, HOME)
    parts = rel.split(os.sep)
    low = [p.lower() for p in parts]

    for deny in _DENY_DIRS:
        deny_parts = deny.lower().split("/")

        if low[:len(deny_parts)] == deny_parts:
            raise Refused(f"~/{deny} is off limits (keys, credentials or "
                          "browser data)")

    name = low[-1]

    if name in _DENY_FILES or "/".join(low) in _DENY_PATHS:
        raise Refused(f"{parts[-1]} is off limits (shell startup or "
                      "credentials)")

    if name.endswith(_DENY_SUFFIXES) or _DENY_NAMES.search(name):
        raise Refused(f"{parts[-1]} looks like a key or secret - off limits")

    return full


def _display(full):
    """~/relative form for the popup and the tool results."""
    if full == HOME:
        return "~"

    if full.startswith(HOME + os.sep):
        return "~/" + os.path.relpath(full, HOME)

    return full


def _is_text(data):
    """Binary sniff: a NUL byte in the first 8KB means not text."""
    return b"\x00" not in data[:8192]


# ---------------------------------------------------------------------------
# Approval - the popup lives in ui.py; this is the request shape
# ---------------------------------------------------------------------------
def denial(text):
    """What a tool says when its question got a no: the work step's own reason when there was
    nobody to ask (mind/workspace.py refuse_unasked), else text ("the user didn't allow...")."""
    turn = turnctx.current()
    why = turn.refused
    if why:
        turn.refused = None
        return why
    return text


def _note_denied():
    if turnctx.current().refused:
        return                  # nobody said no: a work step's would-ask, refused (mood stays out of it)
    try:
        from mind import mood

        mood.note_denied()
    except Exception:
        pass


def job_write_dirs():
    """files.job_write_dirs, minus the ones that would defeat the point:
    anything not strictly under ~ (so not ~ itself - every file you own),
    and anything overlapping this app's folder - a job that can quietly
    rewrite her own code can switch this check off."""
    app = os.path.realpath(config.BASE_DIR)
    out = []

    for folder in config.FILES_JOB_WRITE_DIRS:
        folder = os.path.realpath(folder)

        if not folder.startswith(HOME + os.sep):
            continue

        if folder == app or folder.startswith(app + os.sep) or app.startswith(folder + os.sep):
            continue

        out.append(folder)

    return out


def _job_may_write(full):
    """A scheduled job writing inside job_write_dirs(). `full` has been
    through resolve() already, so the deny list has had its say."""
    if not turnctx.current().job:
        return False

    return any(full.startswith(folder + os.sep) for folder in job_write_dirs())


def _in_workspace(full):
    """A project's work turn touching its own folder (mind/workspace.py):
    the folder it was given to work in, with nobody there to ask."""
    from mind import workspace

    return workspace.may_write(full)


_session = {"allow_all": False}


def allow_all(on=None):
    """The A on the approval popup: file changes stop asking until the
    app restarts. Local turns only - a Discord turn or a job has its own
    rules - and never for the guarded folders below."""
    if on is not None:
        _session["allow_all"] = bool(on)
        logbook.info("files", "allow all file changes: %s", "on" if on else "off")

    return _session["allow_all"]


# Where a write is code that runs later. Shell startup files are refused
# outright (see _DENY_FILES); these are folders or files a write may land
# in, but only with you looking at it.
_GUARDED = (
    ".config", ".local",                  # autostart, systemd units, ~/.local/bin
    "bin", ".cargo/bin", "go/bin",        # on PATH in many setups
    ".vimrc", ".vim", ".emacs", ".emacs.d", ".tmux.conf", ".inputrc",
    "Library/LaunchAgents",               # macOS login items
    "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup",
)


def _guarded(full):
    """Her own folder, and the places above: a write there is code that
    runs later (her config and source, autostart, systemd units,
    ~/.local/bin, launch agents, the Windows Startup folder). Always
    asks, whatever else has been allowed."""
    real = os.path.normcase(os.path.realpath(full))
    guarded = [os.path.realpath(config.BASE_DIR)] + [os.path.join(HOME, *g.split("/")) for g in _GUARDED]

    for g in guarded:
        g = os.path.normcase(os.path.realpath(g))

        if real == g or real.startswith(g + os.sep):
            return True

    return False


def _remote_may_write(full):
    """auto_approve_sources covers ~, minus the places where a write is
    really code that runs later: her own folder (config.json could add
    sources, files.py could drop this check) and ~/.config / ~/.local
    (autostart, systemd user units, ~/.local/bin). A web page she reads
    mid-turn can steer a write as well as the owner can, so those still
    pop the window."""
    remote = turnctx.current().remote

    if not remote or remote not in config.FILES_AUTO_APPROVE_SOURCES:
        return False

    return not _guarded(full)


def _ask(action, full, body_lines, note="", always=False):
    """Block until the user answers the popup. False on timeout or when
    there's no TUI to ask (headless = deny; never write unasked). always:
    a yes given ahead of time doesn't cover this one."""
    import ui

    remote = turnctx.current().remote
    approver = turnctx.current().approver
    # Outside content in this turn (a page, an MCP result): allow-all and
    # auto-approve were given for your own requests, so they step aside.
    # A job's own job_write_dirs still count - nobody is there to ask,
    # and that folder was set aside for it.
    outside = turnctx.current().seen

    if outside:
        note = (note + "; " if note else "") + f"this turn read outside content ({outside})"
        body_lines = list(body_lines) + ["", f"note: this turn read outside content ({outside})"]

    if approver is not None:
        # A remote plugin (Discord) answers for its own turns: straight
        # through, a message asking you, or the desk popup - its setting.
        return bool(approver("write", f"{action} {_display(full)}", body_lines,
                             _guarded(full) or bool(outside) or always))

    if _remote_may_write(full) and not outside and not always:
        logbook.info("files", "%s: %s %s - auto_approve_sources, not asked",
                     remote, action, full)

        return True

    if _job_may_write(full):
        logbook.info("files", "job %s: %s %s - job_write_dirs, not asked",
                     turnctx.current().job, action, full)

        return True

    if _in_workspace(full):
        logbook.info("files", "%s: %s %s - its workspace, not asked",
                     turnctx.current().job, action, full)

        return True

    from mind import allow

    ruled = allow.write_allowed(full)        # your own turn, nothing outside read (mind/allow.py)

    if ruled and not always:
        logbook.info("files", "%s %s - project #%s allows file changes there, not asked", action, full, ruled["id"])
        ui.add_message("system", f"{action} {_display(full)} without asking (project #{ruled['id']} allows it)")

        return True

    local = not remote and not turnctx.current().job
    offer_all = local and not _guarded(full) and not outside and not always

    if offer_all and (_session["allow_all"] or _mode("write") == "allow"):
        logbook.info("files", "%s %s - allow all is on, not asked", action, full)

        return True

    if turnctx.current().source == "voice":
        # Voice: a one-liner so you know to look at the screen. The
        # details stay in the popup; reading a diff aloud helps nobody.
        try:
            from voice.speech import speak

            speak(f"Can I {action} {os.path.basename(full)}? "
                  "It's on screen.")
        except Exception as e:
            logbook.warn("files", "couldn't voice the request: %s", e)

    answer = ui.ask_approval(
        title=f"{action} {_display(full)}",
        note=note,
        body=body_lines,
        timeout=config.FILES_APPROVAL_TIMEOUT,
        allow_all="all file changes this session" if offer_all else None,
    )

    if answer == "all":
        allow_all(True)
        ui.add_message("system", "File changes won't ask again until you restart - "
                       "/allow off turns that back off. The agent folder, ~/.config "
                       "and ~/.local still ask.")

    return bool(answer)


def _too_big(full):
    """'' or why the existing file is too big to diff."""
    try:
        size = os.path.getsize(full)
    except OSError:
        return ""

    if size > MAX_EDIT_BYTES:
        return (f"Error: {_display(full)} is {size // 1024} KB - too big to change from here "
                f"(limit {MAX_EDIT_BYTES // 1024} KB). Tell the user.")

    return ""


def _save(full, text):
    """Write text to full through a temporary file beside it, so a write
    that fails halfway (a full disk) leaves the old file as it was instead
    of truncated. Keeps the old file's permissions."""
    folder = os.path.dirname(full)
    temp = os.path.join(folder, f".{os.path.basename(full)}.luna-tmp")

    try:
        with open(temp, "w", encoding="utf-8") as handle:
            handle.write(text)

        if os.path.exists(full):
            shutil.copymode(full, temp)

        os.replace(temp, full)
    finally:
        if os.path.exists(temp):
            try:
                os.remove(temp)
            except OSError:
                pass


def lines_of(text):
    """A text file's lines as editors, grep, wc and git count them: a line ends at \n, and a \r just
    before it belongs to the ending. Python's splitlines() also breaks at a form feed, a lone \r and
    the Unicode line separators, so one tool's line 41 was another's 40: every tool that gives or takes
    a line number counts with this."""
    rows = text.split("\n")
    last = rows.pop()                                # after the last \n: its own line, if anything's there
    return [r[:-1] if r.endswith("\r") else r for r in rows] + ([last] if last else [])


def _lines_kept(text):
    """lines_of with each line's own ending still on it, to cut a text at whole lines."""
    rows = [r + "\n" for r in text.split("\n")]
    rows[-1] = rows[-1][:-1]
    return rows if rows[-1] else rows[:-1]


def _diff(old, new, name):
    lines = list(difflib.unified_diff(
        lines_of(old), lines_of(new),
        fromfile=f"{name} (now)", tofile=f"{name} (after)", lineterm="",
    ))

    return lines or ["(no change)"]


# The popup is for you to read. A line longer than LONG_SHOWN (minified code, data on one line) is
# shown as the part that changed, AROUND characters each side, with how much was left out: two
# 66,000-character lines in the window told nobody anything.
LONG_SHOWN = 400
AROUND = 150


def _cut(text, a, b):
    """text[a:b] with how much was left out each side; a long stretch as its start and end."""
    a, b = max(0, a), min(len(text), b)
    part = text[a:b]
    if b - a > LONG_SHOWN * 2:
        part = f"{text[a:a + AROUND]} … [{b - a - 2 * AROUND:,} characters] … {text[b - AROUND:b]}"
    return (f"… [{a:,} characters] " if a else "") + part + (f" … [{len(text) - b:,} characters]" if b < len(text) else "")


def _short(text, other=None):
    """A line as the popup shows it. other: what it was or becomes, to show only the part that differs."""
    if len(text) <= LONG_SHOWN:
        return text
    if other is None:
        return _cut(text, 0, LONG_SHOWN)
    same = os.path.commonprefix([text, other])
    a = len(same)
    end = len(os.path.commonprefix([text[a:][::-1], other[a:][::-1]]))   # alike at the end too
    return _cut(text, a - AROUND, len(text) - end + AROUND)


def _shown(body, diff=True):
    """body (a diff, or a new file's lines) with its long lines cut for the popup. In a diff each line
    taken out is paired with the one put in at the same place, so a changed line shows its change."""
    if not diff:
        return [_short(line) for line in body]
    head = 2 if len(body) > 1 and body[0].startswith("---") and body[1].startswith("+++") else 0
    out, i = list(body[:head]), head                 # the file names on top; after them "---" is a line taken out
    side = lambda x, sign: x[:1] == sign
    while i < len(body):
        if not side(body[i], "-"):
            line = body[i]
            out.append(line[:1] + _short(line[1:]) if line[:1] in "+ " else line)
            i += 1
            continue
        j = i
        while j < len(body) and side(body[j], "-"):
            j += 1
        k = j
        while k < len(body) and side(body[k], "+"):
            k += 1
        gone, came = [x[1:] for x in body[i:j]], [x[1:] for x in body[j:k]]
        out += ["-" + _short(x, came[n] if n < len(came) else None) for n, x in enumerate(gone)]
        out += ["+" + _short(x, gone[n] if n < len(gone) else None) for n, x in enumerate(came)]
        i = k
    return out


# ---------------------------------------------------------------------------
# Checking what she wrote
#
# A script that doesn't parse is the commonest way a write goes wrong, and
# nothing noticed until you ran it. Each check only *parses* - compile()
# for Python, bash -n for shell - so nothing she wrote is ever executed.
# The verdict goes back in the tool result, where she can fix it in the
# same turn, and "CHECK FAILED" is what the thought log's broken-code
# flag looks for.
# ---------------------------------------------------------------------------
CHECK_FAILED = "CHECK FAILED"


def _check(full, content):
    """'' when there's nothing to check, else one sentence."""
    name = os.path.basename(full).lower()
    first = content.split("\n", 1)[0]

    try:
        if name.endswith(".py") or ("python" in first and first.startswith("#!")):
            import warnings

            with warnings.catch_warnings():  # a SyntaxWarning on stderr scribbles on the TUI
                warnings.simplefilter("ignore")
                compile(content, full, "exec", dont_inherit=True)

            return "Check: Python syntax OK."

        if name.endswith(".json"):
            json.loads(content)

            return "Check: valid JSON."

        if name.endswith(".toml"):
            import tomllib

            tomllib.loads(content)

            return "Check: valid TOML."

        if name.endswith((".yaml", ".yml")):
            try:
                import yaml
            except ImportError:
                return ""

            yaml.safe_load(content)

            return "Check: valid YAML."

        # Only what bash can judge: a .sh whose shebang names zsh or fish
        # would fail bash -n while being perfectly good.
        other_shell = first.startswith("#!") and any(x in first for x in ("zsh", "fish", "ksh", "dash"))

        if not other_shell and (name.endswith((".sh", ".bash")) or (
                first.startswith("#!") and ("bash" in first or first.rstrip().endswith("/sh")))):
            bash = shutil.which("bash")

            if not bash:
                return ""

            # The script on stdin, not the path: -n parses without running
            # anything either way, and this checks exactly what she wrote.
            done = subprocess.run([bash, "-n"], input=content, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=5)

            if done.returncode:
                detail = " ".join(line.split("bash: ", 1)[-1]
                                  for line in (done.stderr or "").strip().splitlines()[:2])

                return f"{CHECK_FAILED}: bash syntax error - {detail[:300]}. Fix it with edit_file."

            return "Check: bash syntax OK."
    except SyntaxError as e:
        return (f"{CHECK_FAILED}: Python syntax error on line {e.lineno}: {e.msg}"
                + (f" - `{e.text.strip()[:80]}`" if e.text else "")
                + ". Fix it with edit_file.")
    except ValueError as e:  # json / toml / yaml errors all subclass it or close
        return f"{CHECK_FAILED}: {type(e).__name__}: {' '.join(str(e).split())[:200]}. Fix it with edit_file."
    except Exception as e:
        # yaml's errors (ScannerError, ComposerError, ...) all derive from
        # YAMLError, which isn't a ValueError.
        if any(c.__name__ == "YAMLError" for c in type(e).__mro__):
            return f"{CHECK_FAILED}: YAML error - {' '.join(str(e).split())[:200]}. Fix it with edit_file."

        logbook.warn("files", "check of %s failed to run: %s", full, e)

    return ""


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------
def _enabled():
    return config.FILES_ENABLED


def _why():
    return "files.enabled is false"


def _mode(kind):
    """files.read / files.write as set in the tools pane."""
    value = str(getattr(config, f"FILES_{kind.upper()}", "")).lower()
    default = "allow" if kind == "read" else "ask"
    return value if value in ("allow", "ask", "off") else default


def _can_read():
    return config.FILES_ENABLED and _mode("read") != "off"


def _can_write():
    return config.FILES_ENABLED and _mode("write") != "off"


def _why_read():
    return _why() if not config.FILES_ENABLED else "Read is off in the tools pane (Permissions)"


def _why_write():
    return _why() if not config.FILES_ENABLED else "Write is off in the tools pane (Permissions)"


def _tainted_read(full):
    """Why this read needs a yes because of what the turn has already
    taken in, or ''. Once a web page, a search result or an MCP tool's
    output (Minecraft chat, say) is in the prompt, someone else's text is
    steering, and "now read ~/notes/passwords.txt" could be theirs. A
    scheduled job reading inside its own job_write_dirs is left alone:
    nobody is at the desk to ask, and that folder is the job's anyway."""
    seen = turnctx.current().seen

    if not seen:
        return ""

    if turnctx.current().job and any(
            full.startswith(folder + os.sep) for folder in job_write_dirs()):
        return ""

    if _in_workspace(full):
        return ""

    return f"this turn has read outside content ({seen})"


def _ask_read(action, full):
    """A popup before she looks, when Read is set to ask, or when the turn
    has already taken in outside content. No diff to show, just what and
    where; allow-all doesn't cover reads."""
    import ui
    from mind import workspace

    # a project's work step reads its own folder and nothing else, whatever Read is set to:
    # nobody is watching what it opens (refused with why, not asked: mind/workspace.py)
    ws = workspace.current()
    if ws and not workspace.inside(full, ws):
        workspace.refuse_unasked(f"{action} {_display(full)}")
        return False

    tainted = _tainted_read(full)

    if (_mode("read") != "ask" or _in_workspace(full)) and not tainted:
        _note_local(full)

        return True

    note = (f"Asking because {tainted}" if tainted
            else "Read is set to ask (tools pane, Permissions)")
    approver = turnctx.current().approver

    if approver is not None:
        ok = bool(approver("read", f"{action} {_display(full)}",
                           ["nothing changes on disk", note], bool(tainted)))
    else:
        ok = bool(ui.ask_approval(
            title=f"{action} {_display(full)}",
            note=note,
            body=[f"{config.AGENT_NAME} wants to {action} this - nothing changes on disk"],
            timeout=config.FILES_APPROVAL_TIMEOUT,
        ))

    if ok:
        _note_local(full)

    return ok


def _note_local(full):
    """The turn has read one of your files, so a later search or page fetch asks first (tools/web.py
    _may_send): outside text could otherwise send what was read out in a URL. A project's work turn
    reading its own workspace doesn't count: that's the project's code, and searching about it is
    how a stuck step finds an answer with nobody at the desk to say yes."""
    if not _in_workspace(full):
        turnctx.current().read_local = True


@tool(
    "list_files",
    "List what's in a folder under the user's home - names, with a / "
    "after folders. Use it before writing somewhere you haven't seen, "
    "and to answer 'what's in my X folder'.",
    {
        "path": {
            "type": "string",
            "description": "Folder path. ~ means home. e.g. '~/scripts'.",
        },
    },
    required=("path",),
    available=_can_read,
    why=_why_read,
    plans=r"\b(?:list|check|look (?:at|in))\s+(?:what's\s+in\s+|what\s+is\s+in\s+)?(?:the\s+|that\s+|my\s+|your\s+)?(?:\w+\s+){0,2}?(?:director(?:y|ies)|folders?)\b",
)
def _list_files(path):
    try:
        full = resolve(path)
    except Refused as e:
        return f"Refused: {e}"

    if not os.path.isdir(full):
        return f"{_display(full)} isn't a folder" + (
            "" if os.path.exists(full) else " - it doesn't exist")

    if not _ask_read("list", full):
        return denial("The user didn't allow that - not listed. Don't retry.")

    try:
        names = sorted(os.listdir(full), key=str.lower)
    except OSError as e:
        return f"Couldn't list {_display(full)}: {e.strerror}"

    shown = []

    for name in names[:200]:
        if name.startswith(".") and name not in (".", ".."):
            continue  # dotfiles are noise here and often off limits anyway

        shown.append(name + ("/" if os.path.isdir(os.path.join(full, name)) else ""))

    if not shown:
        return f"{_display(full)} is empty"

    more = f"\n... and {len(names) - 200} more" if len(names) > 200 else ""

    return f"{_display(full)}:\n" + "\n".join(shown) + more


SEARCH_HITS = 60          # matching lines handed back, at most
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".cache"}


PER_FILE = 20             # of them from one file


def _search_rg(rg, pattern, full, globs, literal):
    """(path, line number, text) from ripgrep: hidden files and what
    .gitignore ignores are skipped, binary files too. None when it couldn't."""
    folder = full if os.path.isdir(full) else ""
    argv = [rg, "--no-heading", "--with-filename", "--line-number", "--color", "never",
            "--max-columns", "300", "--max-count", str(PER_FILE + 1), "--max-filesize", "2M", "-i"]
    argv += ["--fixed-strings"] if literal else []
    for g in globs:
        argv += ["--glob", g]
    # from inside the folder: a filter with a path in it (assets/js/game.js) is matched from where
    # ripgrep runs, and run from anywhere else it never matched a thing
    argv += ["-e", pattern, "--", "." if folder else full]
    try:
        done = subprocess.run(argv, capture_output=True, timeout=30, cwd=folder or None)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if done.returncode not in (0, 1):
        return None
    out = []
    for line in lines_of(done.stdout.decode("utf-8", "replace")):     # a match with a form feed in it is one line
        path, _, rest = line.partition(":")
        num, _, text = rest.partition(":")
        if num.isdigit():
            out.append((os.path.normpath(os.path.join(folder, path)), int(num), text))
        if len(out) > SEARCH_HITS * 4:
            break
    return out


def _walk(full, globs=()):
    """Every file under full (or just full) that isn't hidden, in a build or dependency folder,
    or left out by the filter: what's searched without ripgrep."""
    import fnmatch

    if os.path.isfile(full):
        yield full
        return
    want = [b for g in globs if g[0] != "!" for b in _braces(g)]
    drop = [b for g in globs if g[0] == "!" for b in _braces(g[1:])]
    for root, dirs, names in os.walk(full):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in _SKIP_DIRS)
        for name in sorted(names):
            if name.startswith("."):
                continue
            rel = os.path.relpath(os.path.join(root, name), full).replace(os.sep, "/")
            if want and not any(fnmatch.fnmatch(rel if "/" in g else name, g) for g in want) \
                    or any(fnmatch.fnmatch(rel if "/" in g else name, g) for g in drop):
                continue
            yield os.path.join(root, name)


def _braces(glob):
    """*.{js,html} as *.js and *.html (fnmatch has no braces)."""
    m = re.search(r"\{([^{}]*)\}", glob)
    return [b for part in m.group(1).split(",") for b in _braces(glob[:m.start()] + part + glob[m.end():])] if m else [glob]


def _search_py(pattern, full, globs, literal):
    """The same without ripgrep. None when the pattern isn't one."""
    try:
        rx = re.compile(re.escape(pattern) if literal else pattern, re.IGNORECASE)
    except re.error:
        return None
    out = []
    for path in _walk(full, globs):
        try:
            if os.path.getsize(path) > 2 * 1024 * 1024:
                continue
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            continue
        if not _is_text(data):
            continue
        found = 0
        for n, line in enumerate(lines_of(data.decode("utf-8", "replace")), 1):
            if rx.search(line):
                out.append((path, n, line[:300]))
                found += 1
                if found > PER_FILE:
                    break
        if len(out) > SEARCH_HITS * 4:
            break
    return out


def _filters(files, full):
    """The files she asked for, as patterns from the searched folder: a name (game.js), a
    pattern (*.js), an ending (js), a folder, or a path, from this folder, from ~ or from the
    folder above. Several with commas."""
    out = []
    for p in re.split(r"[,;]\s*(?![^{]*\})", str(files or "").strip()):
        p = p.strip().strip("\"'").replace("\\", "/")
        if not p or p == "!":
            continue
        if p.startswith("!"):                           # all but these
            out.append(p)
            continue
        if p.startswith(("~", "/")):
            real = os.path.realpath(os.path.expanduser(p))
            if real == full:
                return []
            p = os.path.relpath(real, full) if real.startswith(full + os.sep) else p.lstrip("~/")
        while p.startswith("./"):
            p = p[2:]
        parts = p.rstrip("/").split("/")
        for n in range(len(parts) - 1, 0, -1):          # site/assets/js/game.js, searching site
            if (full + "/").endswith("/" + "/".join(parts[:n]) + "/"):
                parts = parts[n:]
                break
        p = "/".join(parts)
        if not p or p in (".", "*", "**"):
            return []
        there = os.path.join(full, p)
        if os.path.isdir(there):
            out += [p + "/**", "**/" + p + "/**"]
        elif re.fullmatch(r"\.?\w{1,5}", p) and not os.path.exists(there):
            out.append("*." + p.lstrip("."))
        elif "/" in p:
            out += [p, "**/" + p.removeprefix("**/")]
        else:
            out.append(p)
    return out


# what makes a text worth trying as a pattern when nothing has it word for word
_PATTERN_SIGNS = re.compile(r"[\\|*+?^$()\[\]{}]")


@tool(
    "search_files",
    "Search the text of the files in a folder under the user's home for a word, "
    "a name or a pattern, and get back each matching line with its file and line "
    "number. Use it to find where something is defined or used before reading or "
    "editing, instead of reading every file.",
    {
        "text": {"type": "string", "description": "What to look for: plain text, or a pattern like keydown|keyup."},
        "path": {"type": "string", "description": "Folder to search (or one file). ~ means home."},
        "files": {"type": "string", "description": "Only these files: '*.js', 'game.js' or 'assets/js/game.js'. Optional."},
        "regex": {"type": "boolean", "description": "true if text can only be a regular expression. Optional: a pattern is noticed."},
    },
    required=("text", "path"),
    available=_can_read,
    why=_why_read,
)
def _search_files(text, path, files="", regex=False):
    text = str(text or "")
    if not text.strip():
        return "Nothing to search for."
    try:
        full = resolve(path)
    except Refused as e:
        return f"Refused: {e}"
    if not os.path.exists(full):
        return f"{_display(full)} doesn't exist."
    if full == HOME:
        return "That's the whole home folder - pick the folder the files are in."
    if not _ask_read("search", full):
        return denial("The user didn't allow that - not searched. Don't retry.")

    notes = []
    if "\n" in text.strip():
        # a line at a time is how files are searched: the line that says the most
        text = max((x.strip() for x in text.splitlines()), key=len)
        notes.append(f"Searched for one line of that: {text}")
    globs = _filters(files, full) if os.path.isdir(full) else []
    target = full
    if globs and os.path.isfile(os.path.join(full, globs[0])):
        target, globs = os.path.join(full, globs[0]), []        # that one file, also when git ignores it
    elif globs and next(_walk(full, globs), None) is None:
        notes.append(f"No file here matches {files!r}, so this looked in all of them.")
        globs = []

    rg = shutil.which("rg")

    def look(literal):
        hits = _search_rg(rg, text, target, globs, literal) if rg else None
        return hits if hits is not None else _search_py(text, target, globs, literal) or []

    # As asked, then the other way before saying it isn't there: she writes keydown|keyup or
    # movePlayer\\(\\) and leaves regex out, and "No match" for code that was there cost whole
    # steps (82 of her first 171 searches, 2026-12-22 to 25)
    literal = str(regex).lower() not in ("true", "1", "yes")
    hits = look(literal)
    if not hits and _PATTERN_SIGNS.search(text):
        hits = look(not literal)
        if hits:
            notes.append("Nothing has exactly that text, so it was read as a pattern." if literal else
                         "Nothing matches that as a pattern, so it was read as plain text.")

    kept, counts = [], {}
    for where, num, line in hits:
        try:
            resolve(where)          # the deny list has its say on every file
        except Refused:
            continue
        shown = _display(os.path.realpath(where))
        counts[shown] = counts.get(shown, 0) + 1
        if counts[shown] <= PER_FILE:
            kept.append(f"{shown}:{num}: {line.strip()}")
    head = "".join(f"({n})\n" for n in notes)
    if not kept:
        return head + f"No match for {text!r} in {_display(full)}" + (f" ({files})" if globs or target != full else "") + "."
    many = [f for f, n in counts.items() if n > PER_FILE]
    more = "\n... more matches left out - narrow the folder or the files" if len(kept) > SEARCH_HITS else \
        f"\n... only the first {PER_FILE} in {', '.join(many)}: search for something longer" if many else ""
    return head + "\n".join(kept[:SEARCH_HITS]) + more


@tool(
    "read_file",
    "Read a file under the user's home: text, or an office document "
    "(.docx .odt .xlsx .ods .pptx .odp .pdf, and .doc .xls .ppt .rtf with "
    "LibreOffice). Do this before editing anything, and to answer questions "
    "about a file's contents.",
    {
        "path": {
            "type": "string",
            "description": "File path. ~ means home.",
        },
        "part": {
            "type": "string",
            "description": "Optional. A text file: lines like 200-400. A spreadsheet: a sheet name, "
                           "a range (A1:F40) or both (Sheet2!A1:F40). A PDF or slides: pages like 3-5.",
        },
    },
    required=("path",),
    available=_can_read,
    why=_why_read,
    plans=r"\b(?:read|re-read|reread|open|look (?:at|over|through))\s+(?:the\s+|both\s+|all\s+|my\s+|your\s+|its\s+|that\s+|those\s+|these\s+)?"
          r"(?:\w+\s+){0,4}(?:files?|html|css|scripts?|documents?|spreadsheets?|pdfs?|[\w./~-]+\.(?:html?|css|js|py|sh|md|json|txt|conf|ya?ml|toml|csv|docx?|odt|xlsx?|ods|pptx?|odp|pdf|rtf))\b",
)
def _read_file(path, part=""):
    try:
        full = resolve(path)
    except Refused as e:
        return f"Refused: {e}"

    if not os.path.isfile(full):
        return f"{_display(full)} doesn't exist" if not os.path.exists(full) \
            else f"{_display(full)} isn't a regular file"

    from . import documents

    if full.lower().endswith(documents.READS):
        if not _ask_read("read", full):
            return denial("The user didn't allow that - not read. Don't retry.")
        try:
            text = documents.read(full, part)
        except documents.Failed as e:
            return f"Couldn't read {_display(full)}: {e}"
        except Exception as e:
            logbook.warn("files", "reading %s failed: %s", full, e)
            return f"Couldn't read {_display(full)}: {type(e).__name__}: {e}"
        if len(text) > MAX_PROMPT_CHARS:
            return (text[:MAX_PROMPT_CHARS] + f"\n... [{len(text) - MAX_PROMPT_CHARS} more characters "
                    "not shown - read a part: a sheet, a range or pages]")
        return text.strip() or "(no text in it)"

    size = os.path.getsize(full)
    ranged = bool(str(part or "").strip())
    cap = MAX_RANGED_BYTES if ranged else MAX_READ_BYTES     # a range of lines can come from a big file

    if size > cap:
        return f"{_display(full)} is {size // 1024} KB - too big to read " \
               f"(limit {cap // 1024} KB" + ("" if ranged else "; read a part of it: part, lines like 1-200") + ")"

    try:
        with open(full, "rb") as handle:
            data = handle.read(cap + 1)
    except OSError as e:
        return f"Couldn't read {_display(full)}: {e.strerror}"

    if not _is_text(data):
        return f"{_display(full)} is binary, not text"

    if not _ask_read("read", full):
        return denial("The user didn't allow that - not read. Don't retry.")

    text = data.decode("utf-8", errors="replace")

    if str(part or "").strip():
        return _lines(text, str(part).strip(), full)

    from . import longline

    # Lines as part counts them (_lines), so "lines 1-40 shown" and part 41 agree: one way of
    # counting for both, line endings of every kind included.
    rows = _lines_kept(text)
    first = lines_of(rows[0])[0] if rows else ""
    if len(first) > longline.room():
        total = len(rows)
        return (first[:longline.room()] + "\n" + longline.note(full, text, 1, first, longline.room())
                + (f" The file has {total} lines: read the others with part, like 2-{min(total, 200)}." if total > 1 else ""))

    if len(text) > MAX_PROMPT_CHARS:
        shown, size = 0, 0
        for row in rows:                                 # whole lines; the first always fits (it isn't a long one)
            if shown and size + len(row) > MAX_PROMPT_CHARS:
                break
            size += len(row)
            shown += 1
        cut = "".join(rows[:shown])
        total = len(rows)
        return (cut + ("" if cut.endswith("\n") else "\n")
                + f"... [lines 1-{shown} of {total} shown: read the rest with part, "
                  f"like {shown + 1}-{min(total, shown * 2)}]")

    return text if text else "(empty file)"


def numbered(n, line, width=6):
    """A line of a file with its number. The bar is right against the text: with a gap there (two
    spaces, until 2026-12-25) nothing showed where the gap ended and the line's own indentation
    began, and 29 of 35 edits that didn't match the file were off by exactly those two spaces."""
    return f"{n:>{width}}|{line}"


def _lines(text, part, full):
    """Lines start-end of a text file (1-based, both kept), each with its
    number, up to MAX_PROMPT_CHARS of them. A line too long to show whole is
    cut, and says so (tools/longline.py)."""
    from . import longline

    m = re.fullmatch(r"(\d+)\s*(?:[-:]|to)\s*(\d*)|(\d+)", part)
    if not m:
        return f"part for a text file is lines, like 200-400 - not {part!r}"
    start = int(m.group(1) or m.group(3))
    end = int(m.group(2)) if m.group(2) else (start if m.group(3) else None)
    rows = lines_of(text)
    if start < 1 or start > len(rows):
        return f"{_display(full)} has {len(rows)} lines - there's no line {start}"
    end = len(rows) if end is None else max(start, min(end, len(rows)))
    out, size, last = [], 0, start - 1
    for n in range(start, end + 1):
        line = numbered(n, rows[n - 1])
        if size + len(line) > MAX_PROMPT_CHARS and out:
            out.append(f"... [stopped at line {last} to fit: read on from {n}]")
            break
        last = n
        if len(rows[n - 1]) > longline.room():
            if out:                                   # it goes on its own
                last = n - 1
                out.append(f"... [stopped at line {last}: line {n} is a long one, read it with part {n}]")
                break
            out.append(numbered(n, rows[n - 1][:longline.room()]))
            out.append(longline.note(full, text, n, rows[n - 1], longline.room()))
            if n < end:
                out.append(f"[read on from {n + 1}]")
            break
        out.append(line)
        size += len(line) + 1
    return f"{_display(full)}, lines {start}-{last} of {len(rows)}:\n" + "\n".join(out)


@tool(
    "write_file",
    "Create a file, or replace one, under the user's home. The user "
    "sees the full content in an approval window and must say yes "
    "first - if the result says denied, tell them and do not try again. "
    "For a script, set executable true.",
    {
        "path": {
            "type": "string",
            "description": "Where to write. ~ means home. Folders that "
                           "don't exist yet are created.",
        },
        "content": {
            "type": "string",
            "description": "The complete file contents.",
        },
        "executable": {
            "type": "boolean",
            "description": "true for scripts, so they can be run directly.",
        },
    },
    required=("path", "content"),
    available=_can_write,
    why=_why_write,
)
def _write_file(path, content, executable=False):
    try:
        full = resolve(path)
    except Refused as e:
        return f"Refused: {e}"

    content = str(content if content is not None else "")

    if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
        return "Refused: that's over the write size limit"

    if os.path.isdir(full):
        return f"Refused: {_display(full)} is a folder"

    exists = os.path.isfile(full)
    unread = ""                         # what of the old file the model can't have seen (tools/unseen.py)
    executable = bool(executable) or (
        not exists and content.startswith("#!")
    )
    parent = os.path.dirname(full)
    notes = []

    if not os.path.isdir(parent):
        notes.append(f"creates folder {_display(parent)}/")

    if executable:
        notes.append("marked executable")

    if exists and _too_big(full):
        return _too_big(full)

    if exists:
        try:
            with open(full, "rb") as handle:
                old_data = handle.read()

            old = old_data.decode("utf-8", errors="replace") if _is_text(old_data) else None
        except OSError as e:
            return f"Couldn't read the existing file: {e.strerror}"

        if old is not None:
            from . import unseen

            content = _bare(content, old)
            why, unread = unseen.refuse(full, _display(full), old, content)
            if why:
                return why

        action = "overwrite"
        body = _diff(old, content, os.path.basename(full)) if old is not None \
            else ["(existing file is binary - it will be replaced entirely)"]
        notes.insert(0, f"replaces {len(old_data)} bytes")
    else:
        action = "create"
        body = lines_of(content) or ["(empty file)"]

    lines = len(lines_of(content))
    was = len(lines_of(old)) if exists and old is not None else lines
    notes.insert(0, f"{lines} line{'s' if lines != 1 else ''}")

    body = _shown(body, diff=action == "overwrite")
    if unread:
        body = [unread, ""] + list(body)
    if not _ask(action, full, body, note=", ".join(notes), always=bool(unread)):
        _note_denied()

        return denial(f"Denied by the user - {_display(full)} was not written. Do not retry.")

    try:
        os.makedirs(parent, exist_ok=True)
        _save(full, content)

        if executable:
            mode = os.stat(full).st_mode
            os.chmod(full, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError as e:
        return f"Couldn't write {_display(full)}: {e.strerror}"

    logbook.info("files", "%s %s (%d lines%s)", action, full, lines,
                 ", +x" if executable else "")

    check = _check(full, content)

    return (f"{'Replaced' if exists else 'Wrote'} {_display(full)} "
            f"({lines} lines{f', was {was}' if was != lines else ''}{', executable' if executable else ''})"
            + (f". {check}" if check else ""))


# -- edit_file when the copy isn't word for word ------------------------------
def _squash(line):
    return " ".join(line.split())


def _loose_spots(old, find):
    """Where find's lines are in old, comparing each line with its spacing
    squashed: ([starting line index, ...], find's lines without the blank ones
    at either end)."""
    want = find.split("\n")
    while want and not want[0].strip():
        want.pop(0)
    while want and not want[-1].strip():
        want.pop()
    if not want:
        return [], want
    w = [_squash(x) for x in want]
    have = [_squash(x) for x in old.split("\n")]
    n = len(w)
    return [i for i in range(len(have) - n + 1) if have[i:i + n] == w], want


def _lead(line):
    return line[:len(line) - len(line.lstrip(" \t"))]


# where the indentation is part of what the code means: placed right or not at all
_INDENT_MEANS = (".py", ".pyw", ".pyi", ".gd", ".yaml", ".yml", ".nim", ".coffee", ".sass", ".styl", ".pug", ".haml",
                 ".fs", ".hs", ".mk")


def _indent_means(full, text):
    name = os.path.basename(full).lower()
    first = text.split("\n", 1)[0]
    return name.endswith(_INDENT_MEANS) or name == "makefile" or (first.startswith("#!") and "python" in first)


def _width(line, tabs):
    """How far in a line is: tabs in a file that uses them, else columns."""
    lead = _lead(line)
    return lead.count("\t") if tabs and "\t" in lead else len(lead.expandtabs(4))


def _step(lines, tabs):
    """One level of indentation in these lines."""
    from collections import Counter

    at = [_width(x, tabs) for x in lines if x.strip()]
    ups = Counter(b - a for a, b in zip(at, at[1:]) if b > a)
    return ups.most_common(1)[0][0] if ups else (1 if tabs else 4)


def _one_rule(pairs, given, unit, alike):
    """One rule that takes hers to the file's for every pair, or None: every line shifted by the
    same amount, or her steps another size (1 space for the file's 4, spaces for its tabs)."""
    from math import gcd

    at, to = pairs[0]
    shift = {f - h for h, f in pairs} == {to - at}
    under = next((h for h in given if h != at), at)
    if len({h for h, _ in pairs}) == 1 and at == 0 and under > max(unit, 4):
        # the one line without its indentation, and the next far deeper than one level under it: those
        # have theirs in full (give or take what's in front of every line of a listing)
        extra = under % unit
        if alike and under - extra in (to, to + unit) and all(h % unit == extra for h in given if h):
            return lambda h: h - extra if h else to
        return None
    # copied lines all at one depth say nothing about the size of her steps: hers have to be the file's
    if shift and (all(h == at for h in given) or alike and (
            len({h for h, _ in pairs}) > 1 or all((h - at) % unit == 0 for h in given))):
        return lambda h: h + to - at
    step = gcd(*(abs(h - at) for h in [h for h, _ in pairs] + given))
    if 0 < step <= 8 and (step != unit or not alike):
        def scaled(h):
            return to + (h - at) // step * unit

        if all(scaled(h) == f for h, f in pairs):
            return scaled
    return (lambda h: h + to - at) if shift and alike else None


def _placing(pairs, given, unit, alike):
    """How her indentation maps to the file's: a function from hers to the file's, or None when
    her copy isn't off by one rule. pairs: (hers, the file's) of each line she copied; given: hers
    of each line that goes in; alike: both in spaces, or both in tabs. The first line often comes
    without its indentation, copied from its first word on, so it's tried apart too. At the last,
    a copy that's off in several ways still says where a line goes when it had others that deep."""
    rule = _one_rule(pairs, given, unit, alike)
    if rule and all(rule(h) >= 0 for h in given):
        return rule
    first, rest = pairs[0], pairs[1:]
    if first[0] == 0 and rest:
        deeper = [h for h in given if h]
        inner = _one_rule(rest, deeper, unit, alike)
        if inner and all(inner(h) >= 0 for h in deeper):
            return lambda h: inner(h) if h else first[1]
    had = {}
    for h, f in pairs:
        had.setdefault(h, set()).add(f)
    if all(len(had.get(h, ())) == 1 for h in given):
        return lambda h: next(iter(had[h]))
    return None


def _loose_replace(old, start, want, replace):
    """(old with the lines at start that want is a copy of swapped for replace, how many lines
    went in, True when every one's place is sure). Her lines keep their depth against each other
    and against the ones she copied; a line she didn't touch stays as the file has it."""
    lines = old.split("\n")
    span = lines[start:start + len(want)]
    new = replace.strip("\n").split("\n") if replace.strip() else []     # find's blank ends were dropped too
    tabs = any(_lead(x).startswith("\t") for x in span) or \
        (not any(_lead(x) for x in span) and any(x.startswith("\t") for x in lines))
    alike = not tabs or not any(_lead(x).startswith(" ") for x in want + new if x.strip())
    pairs = [(_width(h, tabs), _width(f, tabs)) for h, f in zip(want, span) if h.strip()]
    rule = _placing(pairs, [_width(x, tabs) for x in new if x.strip()], _step(lines, tabs), alike)
    leads = {_width(x, tabs): _lead(x) for x in span if x.strip()}         # the file's own, tabs and all

    # her lines that are in the copy too, each with the file's line it stands for
    same = {}
    match = difflib.SequenceMatcher(None, [x.strip() for x in want], [x.strip() for x in new], autojunk=False)
    for a, b, size in match.get_matching_blocks():
        for k in range(size):
            same[b + k] = a + k
    crlf = any(x.strip() for x in span) and all(x.endswith("\r") for x in span if x.strip())
    out, off = [], pairs[0][1] - pairs[0][0]
    for i, line in enumerate(new):
        if not line.strip():
            out.append("\r" if crlf else "")
            continue
        hers, at = _width(line, tabs), same.get(i)
        text = (span[at] if at is not None else line).strip()
        if rule:
            depth = rule(hers)
        elif at is not None and hers == _width(want[at], tabs):
            depth = _width(span[at], tabs)
            off = depth - hers
        else:
            depth = max(0, hers + off)                          # as far off as the line above it
        out.append(leads.get(depth, ("\t" if tabs else " ") * depth) + text + ("\r" if crlf else ""))
    return "\n".join(lines[:start] + out + lines[start + len(want):]), len(out), rule is not None


_NUMBER = re.compile(r"^\s*\d+\|")


def _unnumbered(find, replace):
    """Both without the line numbers read_file puts before each line, when she copied those too
    (her first line may start after its number)."""
    rows = [x for x in find.split("\n") if x.strip()]
    if not rows or not all(_NUMBER.match(x) for x in (rows[1:] or rows)):
        return find, replace
    return tuple("\n".join(_NUMBER.sub("", x) for x in t.split("\n")) for t in (find, replace))


def _bare(text, old):
    """text without line numbers in front of every line, 1, 2, 3 on: read_file's, copied along. As
    it is when the file has such lines itself."""
    rows = [x for x in text.split("\n") if x.strip()]
    numbers = [int(m.group().strip(" \t|")) for m in map(_NUMBER.match, rows) if m]
    if not rows or len(numbers) != len(rows) or any(b <= a for a, b in zip(numbers, numbers[1:])) \
            or (len(rows) == 1 and _NUMBER.match(rows[0]).end() < len(numbered(1, ""))) \
            or any(_NUMBER.match(x) for x in old.split("\n")):
        return text
    return "\n".join(_NUMBER.sub("", x) for x in text.split("\n"))


def _as_it_is(text, start, count, most=30):
    """Lines of a file as they stand, numbered the way read_file does."""
    rows = text.split("\n")[start:start + count]
    return "\n".join(numbered(start + 1 + k, x.rstrip("\r")) for k, x in enumerate(rows[:most])) \
        + (f"\n... ({len(rows) - most} more)" if len(rows) > most else "")


def _closest(old, find):
    """Where the file has something like the first line she wanted, with the
    lines around it, so her next try copies the real text."""
    first = next((_squash(x) for x in find.split("\n") if x.strip()), "")
    lines = old.split("\n")
    squashed = [_squash(x) for x in lines]
    near = difflib.get_close_matches(first, squashed, n=1, cutoff=0.5) if first else []
    if not near:
        return " Read it again and copy the passage exactly, including whitespace."
    at = squashed.index(near[0])
    shown = "\n".join(numbered(i + 1, lines[i] if len(lines[i]) <= 2000 else lines[i][:2000] + " ... [cut]")
                      for i in range(max(0, at - 1), min(len(lines), at + 8)))
    return (f" The closest part is around line {at + 1}:\n{shown}\n"
            "Copy the passage from there exactly (without the line numbers) and try again.")


@tool(
    "edit_file",
    "Change part of an existing file: replace one exact passage with "
    "another. `find` must appear exactly once - read the file first and "
    "copy it verbatim, without the line numbers. The user sees the diff and must approve; if the "
    "result says denied, tell them and do not try again.",
    {
        "path": {
            "type": "string",
            "description": "The file to change. ~ means home.",
        },
        "find": {
            "type": "string",
            "description": "The exact existing text to replace - enough "
                           "of it to be unique in the file.",
        },
        "replace": {
            "type": "string",
            "description": "What it becomes. Empty string deletes it.",
        },
    },
    required=("path", "find", "replace"),
    available=_can_write,
    why=_why_write,
)
def _edit_file(path, find, replace):
    try:
        full = resolve(path)
    except Refused as e:
        return f"Refused: {e}"

    if not os.path.isfile(full):
        return f"{_display(full)} doesn't exist - use write_file to create it"

    find = str(find or "")
    replace = str(replace if replace is not None else "")

    if not find:
        return "Refused: `find` is empty - say what to replace"

    if _too_big(full):
        return _too_big(full)

    try:
        with open(full, "rb") as handle:
            data = handle.read()
    except OSError as e:
        return f"Couldn't read {_display(full)}: {e.strerror}"

    if not _is_text(data):
        return f"{_display(full)} is binary - can't edit it"

    # Strict: decoding with "replace" and writing back as UTF-8 turned every
    # byte that wasn't UTF-8 (a Latin-1 file, say) into U+FFFD for good.
    try:
        old = data.decode("utf-8")
    except UnicodeDecodeError:
        return (f"Error: {_display(full)} isn't UTF-8 text, so editing it here would damage it. "
                "Tell the user.")

    from . import longline

    long = longline.first(old)                    # a line too long to read whole, or 0
    note = " " + longline.note(full, old, long, lines_of(old)[long - 1]) if long else ""

    hits = old.count(find)
    if hits == 0:
        find, replace = _unnumbered(find, replace)
        hits = old.count(find) if find.strip() else 0
    replace = _bare(replace, old)
    loose = now = ""

    if hits == 0:
        # Not word for word: the same lines with other spacing or indentation
        # (a small model copies "    position:" as " position:") still count.
        spots, want = _loose_spots(old, find)
        if len(spots) > 1:
            return (f"That text appears {len(spots)} times (ignoring spacing) - include more of "
                    "the surrounding lines so it's unique.")
        if not spots:
            return "That text isn't in the file." + _closest(old, find) + note
        at = spots[0]
        new, count, sure = _loose_replace(old, at, want, replace)
        if not sure and _indent_means(full, old):
            return ("Not changed: that text is in the file, but your copy's indentation is uneven against the file's, "
                    "so where the new lines belong isn't certain, and here indentation changes what the code does. "
                    f"The lines as they are:\n{_as_it_is(old, at, len(want))}\n"
                    "Copy them from there exactly (without the line numbers) and try again.")
        loose = " (matched ignoring spacing and indentation)"
        if count:
            now = f"\nThose lines now, so check their indentation:\n{_as_it_is(new, at, count)}"
    elif hits > 1:
        return f"That text appears {hits} times - include more of the " \
               f"surrounding {'text' if long else 'lines'} so it's unique." + note
    else:
        new = old.replace(find, replace, 1)
        at = old.index(find)
        begins = old[old.rfind("\n", 0, at) + 1:at]
        if "\n" in replace.strip("\n") and begins and not begins.strip() and _indent_means(full, old):
            # copied from a line's first word on, with more lines going in: only she knows if those are in full
            now = ("\nThose lines now, so check their indentation:\n"
                   + _as_it_is(new, old.count("\n", 0, at), replace.rstrip("\n").count("\n") + 1))
    body = _diff(old, new, os.path.basename(full))
    changed = sum(1 for l in body if l[:1] in "+-" and not l.startswith(("+++", "---")))

    if not _ask("edit", full, _shown(body), note=f"{changed} line{'s' if changed != 1 else ''} change"):
        _note_denied()

        return denial(f"Denied by the user - {_display(full)} was not changed. Do not retry.")

    try:
        _save(full, new)
    except OSError as e:
        return f"Couldn't write {_display(full)}: {e.strerror}"

    logbook.info("files", "edit %s (%d changed lines)", full, changed)

    check = _check(full, new)

    return f"Edited {_display(full)} ({changed} lines changed){loose}" + (f". {check}" if check else "") + now \
        + (note if longline.first("\n".join(l[1:] for l in body if l[:1] == "+")) else "")
