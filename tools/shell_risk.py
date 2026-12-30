"""Which commands still ask when you've said yes to all (tools/shell.py).

"Yes to all commands this session" is for watching the model work without
pressing yes on every `ls` and test run. It never covers a command that
deletes, overwrites, stops or uninstalls something, uses the network,
runs code that isn't on the line, writes where code runs later (shell
startup files, ~/.config, ~/.local, Luna's own folder), or touches keys
and passwords. Those keep asking, every time. Installs into the project
folder, git clone, git pull and git fetch are the network it does cover:
they're part of a coding job. An install that lands anywhere else (the
system, ~/.local, Luna's own Python) still asks. STILL_ASKS says all this
where you press it.

    reason(command, cwd)   "" when it may run without asking, else why it asks

It reads the command the way bash would split it (quotes, ;, &&, |, new
lines), and anything it can't read clearly asks. A pattern can't catch
everything a shell can do (a script it runs could delete files, and the
script's text isn't on the line), which is why this is a convenience you
turn on for a session you're watching, not a setting that lasts.
"""
import os
import re
import shlex
import shutil
import sys

# commands that delete, move, overwrite, wipe or format
DELETE = {"rm", "rmdir", "unlink", "shred", "srm", "wipe", "truncate", "dd", "wipefs", "fdisk", "sfdisk",
          "parted", "mkswap", "mv", "rename", "chattr"}
# stopping things, and the machine itself
STOP = {"kill", "pkill", "killall", "reboot", "shutdown", "poweroff", "halt"}
# sending data off the machine, or opening a way in
NETWORK = {"curl", "wget", "nc", "ncat", "netcat", "socat", "ssh", "scp", "sftp", "ftp", "telnet", "rsync",
           "rclone", "aria2c"}
# accounts, scheduled jobs and the like
ACCOUNTS = {"passwd", "chpasswd", "usermod", "useradd", "userdel", "groupdel", "visudo", "crontab", "at"}
# interpreters: fine running a file you can see, not code from a string or stdin
INLINE = {"bash", "sh", "zsh", "dash", "fish", "ksh", "python", "python3", "perl", "ruby", "node", "php", "lua"}
# a word before the real command (sudo asks on its own, before this)
WRAPPERS = {"xargs", "nice", "nohup", "env", "time", "timeout", "watch", "exec", "command", "builtin",
            "stdbuf", "ionice", "doas", "sudo", "parallel", "strace", "chroot", "flock", "setsid"}
SECRETS = re.compile(r"(\.ssh|\.gnupg|\.aws|\.netrc|\.kube|ai-voice/[\w.-]*\.json|id_(rsa|ed25519|ecdsa)"
                     r"|\.pem\b|/etc/shadow|/etc/sudoers|keyring|passw(or)?d|tokens?\.txt|secrets?)", re.I)
POWERSHELL = re.compile(r"\b(remove-item|del|erase|rd|rmdir|rm|move-item|mv|clear-content|set-content|out-file"
                        r"|stop-process|kill|stop-service|restart-computer|stop-computer|format-volume|clear-disk"
                        r"|invoke-webrequest|iwr|invoke-restmethod|irm|curl|wget|invoke-expression|iex"
                        r"|start-process|encodedcommand|uninstall-package|remove-appxpackage)\b"
                        r"|\$\(|(^|[;|]\s*)&\s*[\$\"'(]", re.I)
SEPARATORS = {";", ";;", "&&", "||", "|", "&", "(", ")", "|&"}
# shlex runs punctuation together (";(" or "&&("): these split it back into bash's own operators
OPERATORS = sorted({";;", "&&", "||", "|&", ">>", "<<<", "<<", "&>>", "&>", ">|", ">&", "<&",
                    ";", "&", "|", "(", ")", "<", ">"}, key=len, reverse=True)
WRITES = (">", ">|", "&>", ">>", "&>>")      # redirections that write a file
REDIRECTS = WRITES + ("<", "<<", "<<<", "<&", ">&")
UNSEEN = re.compile(r"[$*?\[{]")             # a name the line doesn't spell out
# package managers that install for the whole system or your user: every install from them asks
SYSTEM_PACKAGES = {"apt", "apt-get", "dnf", "yum", "pacman", "zypper", "flatpak", "snap", "brew", "port",
                   "gem", "bundle", "pipx", "rpm", "dpkg"}
SYSTEM_INSTALLS = re.compile(r"(?<![\w-])(install|reinstall|localinstall|groupinstall|add|update|upgrade"
                             r"|dist-upgrade|full-upgrade|distro-sync|downgrade|swap|sync|remote-add"
                             r"|remote-modify|tap|link|inject|refresh)\b|(^|\s)-[SUi]\w*")
# the ones that install into the project folder unless told otherwise
JS_PACKAGES = {"npm", "pnpm", "yarn", "bun"}
PIP = re.compile(r"pip(3(\.\d+)?)?")
# a package tool's setting that says where packages come from (PIP_INDEX_URL, npm_config_registry, UV_INDEX...)
SOURCE_SETTING = re.compile(r"(PIP|UV|POETRY|PIPX|NPM_CONFIG|YARN|PNPM|BUN|CARGO|BUNDLE|GEM)_\w*"
                            r"(INDEX|REGISTR|FIND_LINKS|TRUSTED_HOST|MIRROR|SOURCE)\w*=", re.I)
# a git setting that runs a program, or brings hooks that do (GIT_SSH_COMMAND=./x git pull)
GIT_RUNS = re.compile(r"GIT_(SSH|SSH_COMMAND|PROXY_COMMAND|ASKPASS|EXEC_PATH|TEMPLATE_DIR|EXTERNAL_DIFF"
                      r"|CONFIG\w*)=")
# git settings that run a program, or pull in a file that can set one: in a -c on the line or a git config
GIT_RUNS_KEY = re.compile(r"core\.(hookspath|sshcommand|editor|pager|fsmonitor|askpass|gitproxy)|sequence\.editor"
                          r"|pager\..+|alias\..+|filter\..+|diff\..+\.(textconv|command)|merge\..+\.driver"
                          r"|credential\.(.+\.)?helper|gpg(\..+)?\.program|include\.path|includeif\..+", re.I)
# words in a config change that point at a package source
SOURCE_WORDS = re.compile(r"registry|index|mirror|source|repositor|find-links|trusted-host", re.I)
# options that point an install at another source
SOURCE_FLAG = re.compile(r"(^|\s)(--registry|--index-url|--extra-index-url|--default-index|--index|--find-links"
                         r"|--trusted-host)(?=[\s=]|$)")
# what publishing is called, per tool
PUBLISH = {"npm": "publish", "pnpm": "publish", "yarn": "publish", "bun": "publish", "cargo": "publish",
           "poetry": "publish", "uv": "publish", "flit": "publish", "hatch": "publish", "gem": "push",
           "twine": "upload"}
PYTHON = re.compile(r"python(3(\.\d+)?)?")


STILL_ASKS = ("deleting, moving or overwriting, stopping things, sudo, keys and private files, writing where code "
              "runs later (~/.config, ~/.local, Luna's own folder), code hidden in the line, and the network apart "
              "from installing into the project folder, git clone, git pull and git fetch")


def _segments(line):
    """One line as bash splits it: [words] per simple command, or None when it can't be read clearly."""
    try:
        lex = shlex.shlex(line, posix=True, punctuation_chars=";&|()<>")
        lex.whitespace_split = True
        lex.commenters = ""
        tokens = list(lex)
    except ValueError:
        return None
    split = []
    for t in tokens:
        while t and set(t) <= set(";&|()<>"):
            op = next(o for o in OPERATORS if t.startswith(o))
            split.append(op)
            t = t[len(op):]
        if t:
            split.append(t)
    out, cur = [], []
    for t in split:
        if t in SEPARATORS:
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(t)
    if cur:
        out.append(cur)
    return out


def _full(path, cwd):
    p = os.path.expanduser(path)
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(cwd, p))


def _code_runs_later(full):
    """A shell startup file, ~/.config, ~/.local, Luna's own folder...: the files tool's own lists."""
    from . import files

    if os.path.basename(full) in files._DENY_FILES:
        return True
    try:
        return bool(files._guarded(full))
    except Exception:
        return True


def _onto(target, cwd, append=False):
    """Why writing to target asks ('' when it doesn't)."""
    if target.startswith("&") or target in ("/dev/null", "/dev/stdout", "/dev/stderr"):
        return ""
    if UNSEEN.search(target):
        return f"it writes to {target}, a name the line doesn't spell out"
    full = _full(target, cwd)
    if _code_runs_later(full):
        return f"it writes to {target}, where code runs later"
    if not append and os.path.exists(full) and not os.path.isdir(full):
        return f"it overwrites {target}"
    return ""


KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{", "}", "done", "fi"}


def _name(words):
    """Index of the command word, past X=1 assignments and bash keywords (do rm "$f" is rm)."""
    i = 0
    while i < len(words) and (words[i] in KEYWORDS or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[i])):
        i += 1
    return i


def _command(words, cwd):
    """Why one simple command (redirections already taken out) asks."""
    i = _name(words)
    if i >= len(words):
        return ""
    w = words[i]
    name, args = os.path.basename(w).lower(), words[i + 1:]
    if any(SOURCE_SETTING.match(x) for x in words[:i]):
        return f"{name} changes where packages come from"
    if name == "git" and any(GIT_RUNS.match(x) for x in words[:i]):
        return "git can run a command given on the line"
    if UNSEEN.search(w):
        return f"it runs a command named by {w}"
    if name in WRAPPERS:
        # whatever it wraps: check from every later word, so xargs -I {} rm {} is still rm
        for j in range(len(args)):
            why = _command(args[j:], cwd)
            if why:
                return why
        return ""
    flags = " ".join(args)
    files = [a for a in args if not a.startswith("-")]
    if name in DELETE or re.fullmatch(r"mkfs(\.\w+)?", name):
        return f"{name} can delete, move or overwrite files"
    if name in STOP:
        return f"{name} stops things"
    if name in NETWORK:
        return f"{name} sends or fetches over the network"
    if name in ACCOUNTS:
        return f"{name} changes accounts or scheduled jobs"
    if name in INLINE:
        if re.search(r"(^|\s)-[a-zA-Z]*[ce](\s|$)", flags):
            return f"{name} runs code from a string on the line"
        if not files or re.search(r"(^|\s)-s(\s|$)", flags):
            return f"{name} runs code it reads in, not a file on the line"
    if name == "find" and re.search(r"(^|\s)-(delete|exec|execdir|ok|okdir|fprint|fprintf|fls)\b", flags):
        return "find deletes or runs a command on what it finds"
    if name in ("sed", "perl") and re.search(r"(^|\s)(-[a-zA-Z]*i|--in-place)", flags):
        return f"{name} -i rewrites files in place"
    if name in ("chmod", "chown", "chgrp"):
        if re.search(r"(^|\s)-[a-zA-Z]*R", flags) or "000" in args:
            return f"{name} changes permissions on a whole tree"
        for f in [a for a in args[1:] if not a.startswith("-")]:
            why = _onto(f, cwd, append=True)
            if why:
                return why
    if name in ("cp", "install", "ln") and len(files) >= 2:
        target, sources = files[-1], files[:-1]
        why = _onto(target, cwd)
        if why:
            return f"{name}: {why}"
        full = _full(target, cwd)
        if os.path.isdir(full):
            for s in sources:
                inside = os.path.join(full, os.path.basename(s.rstrip("/")))
                if UNSEEN.search(s) or os.path.exists(inside):
                    return f"{name} overwrites what's in {target}"
    if name == "tee":
        append = bool(re.search(r"(^|\s)(-[a-zA-Z]*a|--append)(\s|$)", flags))
        for f in files:
            why = _onto(f, cwd, append=append)
            if why:
                return f"tee: {why}"
    if name == "git" and _git_setting_runs(args):
        return "git can run a command given on the line"
    if name == "git" and re.search(r"(?<![\w-])(reset\s+--hard|clean\b|push\b|checkout\s+(--|\.)|restore\b"
                                   r"|branch\s+-D|stash\s+(drop|clear)\b|rebase\b|filter-branch|filter-repo|rm\b"
                                   r"|config\s+--(global|system))",
                                   flags):
        return "git can throw work away, use the network, or change your settings"
    if name == "git" and {"clone", "pull", "fetch"} & set(args):
        return _git_get(args, flags, cwd)
    if name == "git" and "init" in args and re.search(r"(^|\s)--template([\s=]|$)", flags):
        return "git can run a command given on the line"
    if name == "systemctl" and re.search(r"\b(stop|disable|enable|mask|kill|restart|reboot|poweroff|halt|isolate|link|edit)\b",
                                         flags):
        return "systemctl stops, starts at boot or changes a service"
    if name == "service" and re.search(r"\b(stop|restart|force-reload)\b", flags):
        return "service stops or restarts a service"
    if name in ("docker", "podman") and re.search(r"\b(rm|rmi|prune|kill|stop|down)\b", flags):
        return f"{name} removes or stops containers"
    if name in ("apt", "apt-get", "dnf", "yum", "pacman", "zypper", "pip", "pip3", "npm", "pnpm", "yarn",
                "flatpak", "snap", "cargo", "brew", "gem", "pipx", "uv") and \
            re.search(r"(\b(remove|purge|autoremove|uninstall|erase)\b|(^|\s)-R)", flags):
        return f"{name} uninstalls"
    why = _outward(name, args) or _install(w, name, args, cwd)
    if why:
        return why
    if name in ("eval", "source", "."):
        return f"{name} runs code that isn't on the line"
    if name == "base64" and re.search(r"(^|\s)(-d|--decode)\b", flags):
        return "base64 decodes something hidden"
    return ""


def _git_setting_runs(args):
    """A git setting on the line that runs a program: -c core.hooksPath=x, --config-env, or
    git config setting one for later (git -c user.name=Luna commit is fine)."""
    keys = []
    for k, a in enumerate(args):
        if a in ("-c", "--config-env") and k + 1 < len(args):
            keys.append(args[k + 1].split("=", 1)[0])
        elif a.startswith("--config-env="):
            keys.append(a.split("=", 2)[1])
    if "config" in args and not {"--get", "--get-all", "--get-regexp", "--list", "-l", "get", "list"} & set(args):
        keys += args[args.index("config") + 1:]
    return any(GIT_RUNS_KEY.fullmatch(k) for k in keys)


def _git_get(args, flags, cwd):
    """Why a git clone, pull or fetch asks ('' when it doesn't): a command given to git on the
    line (a --template brings hooks, which run during the clone), or files landing where code
    runs later (in Luna's own folder, a pull is an update)."""
    if re.search(r"(^|\s)(-c|--config|--config-env|--upload-pack|-u|--template)([\s=]|$)|\bext::", flags):
        return "git can run a command given on the line"
    for a in args:
        if a.startswith("-") or "://" in a or re.match(r"[\w.-]+@[\w.-]+:", a):
            continue
        if UNSEEN.search(a):
            return f"git is given {a}, a name the line doesn't spell out"
        if "/" in a and _code_runs_later(_full(a, cwd)):
            return f"git writes to {a}, where code runs later"
    return "git writes here, where code runs later" if _code_runs_later(os.path.normpath(cwd)) else ""


def _outward(name, args):
    """Why a package tool asks that isn't about where an install lands: it sends your code out,
    changes where packages come from, or downloads a program and runs it in one go."""
    flags = " ".join(args)
    pip = bool(PIP.fullmatch(name)) or args[:2] == ["-m", "pip"] and bool(PYTHON.fullmatch(name)) \
        or name == "uv" and args[:1] == ["pip"]
    if name in PUBLISH and PUBLISH[name] in args:
        return f"{name} {PUBLISH[name]} sends your code out"
    if name in ("export", "declare", "typeset"):
        if any(SOURCE_SETTING.match(a) for a in args):
            return f"{name} changes where packages come from"
        if any(GIT_RUNS.match(a) for a in args):
            return f"{name} sets git up to run a command"
    if pip or name in JS_PACKAGES | {"poetry", "uv", "cargo", "gem", "bundle"}:
        if SOURCE_FLAG.search(flags) or pip and re.search(r"(^|\s)-[if](\s|$)", flags):
            return f"{name} changes where packages come from"
        setting = "config" in args and ({"set", "add"} & set(args) or name == "poetry") \
            or name in JS_PACKAGES and args[:1] == ["set"]
        if setting and SOURCE_WORDS.search(flags) or "config" in args and "edit" in args \
                or name == "poetry" and "source" in args and "add" in args \
                or name == "gem" and "sources" in args and {"--add", "-a"} & set(args):
            return f"{name} changes where packages come from"
    if name in ("npx", "bunx", "uvx", "pnpx"):
        return f"{name} runs a package straight off the network"
    first = next((a for a in args if not a.startswith("-")), "")
    if name in JS_PACKAGES and first in ("dlx", "create") or name in ("npm", "bun") and first in ("exec", "x") \
            or name == "npm" and first == "init" and [a for a in args[1:] if not a.startswith("-")] \
            or name == "pipx" and first == "run":
        return f"{name} {first} runs a package straight off the network"
    return ""


def _install(word, name, args, cwd):
    """Why an install asks ('' when it doesn't, or isn't one): under yes to all, only an
    install that can only land in the project folder goes ahead."""
    # the subcommand wherever it is: an option's value (--prefix x, +nightly) can come first
    sub = next((a for a in args if a in ("install", "i", "add", "ci", "update", "up", "upgrade", "link", "global",
                                         "fetch", "get", "sync", "lock", "tool", "pip")), "")
    flags = " ".join(args)
    if name in SYSTEM_PACKAGES:
        return f"{name} installs for the whole system" if SYSTEM_INSTALLS.search(flags) else ""
    if name in JS_PACKAGES and (sub in ("install", "i", "add", "ci", "update", "up", "upgrade", "link", "global")
                                or (name == "yarn" and not [x for x in args if not x.startswith("-")])):
        if sub in ("link", "global") or re.search(r"(^|\s)(-g|--global|--location[= ]global)(?=[\s=]|$)", flags):
            return f"{name} installs for the whole system"
        if re.search(r"(^|\s)--prefix(?=[\s=]|$)", flags):
            return f"{name} installs outside the project (--prefix)"
        return _into_project(name, cwd)
    if name == "cargo" and sub in ("add", "update", "fetch"):
        return _into_project(name, cwd)
    if name == "cargo" and sub == "install":
        return "cargo install puts programs in ~/.cargo/bin, where code runs later"
    if name == "go" and sub == "install":
        return "go install puts programs in ~/go/bin, where code runs later"
    if name == "go" and sub == "get":
        return _into_project(name, cwd)
    if name == "poetry" and sub in ("add", "install", "update"):
        return _into_project(name, cwd)
    if name == "uv":
        if sub == "tool":
            return "uv tool installs programs for your user"
        if sub in ("add", "sync", "lock"):
            return _into_project(name, cwd)
        if sub == "pip" and "install" in args:
            return _pip(args, os.environ.get("VIRTUAL_ENV") or _venv_above(cwd), "uv pip", cwd)
        return ""
    if PIP.fullmatch(name) and "install" in args:
        return _pip(args, _venv_of(word, cwd), name, cwd)
    if PYTHON.fullmatch(name) and args[:2] == ["-m", "pip"] and "install" in args:
        return _pip(args, _venv_of(word, cwd), "pip", cwd)
    return ""


def _into_project(name, cwd):
    return f"{name} installs into {_shown(cwd)}, where code runs later" if _code_runs_later(os.path.normpath(cwd)) else ""


def _shown(path):
    from . import files

    return "~" + path[len(files.HOME):] if path == files.HOME or path.startswith(files.HOME + os.sep) else path


def _venv_of(word, cwd):
    """The virtual environment a pip or python on the line belongs to, or '' when it isn't one's."""
    exe = _full(word, cwd) if "/" in word else shutil.which(word)
    if not exe:
        return ""
    root = os.path.dirname(os.path.dirname(os.path.abspath(exe)))     # not realpath: a venv's python links out of it
    return root if os.path.isfile(os.path.join(root, "pyvenv.cfg")) else ""


def _venv_above(cwd):
    """The .venv uv pip finds on its own: in this folder or one above it."""
    d = os.path.normpath(cwd)
    while True:
        if os.path.isfile(os.path.join(d, ".venv", "pyvenv.cfg")):
            return os.path.join(d, ".venv")
        if os.path.dirname(d) == d:
            return ""
        d = os.path.dirname(d)


def _pip(args, venv, name, cwd):
    """Why a pip install asks: it's sent outside the project, or the Python it installs into
    isn't a project's own (system Python, ~/.local, Luna's own)."""
    m = re.search(r"(?:^|\s)(--user|--target|-t|--prefix|--root|--system|--python|-p)(?=[\s=]|$)", " ".join(args))
    if m:
        return f"{name} installs outside the project ({m.group(1)})"
    if not venv:
        return f"{name} installs into system Python or ~/.local, not a project's own"
    real = os.path.realpath(venv)
    if sys.prefix != sys.base_prefix and real == os.path.realpath(sys.prefix):
        return f"{name} would install into Luna's own Python"
    if _code_runs_later(real):
        return f"{name} installs into {_shown(venv)}, where code runs later"
    return ""


def _segment(words, cwd):
    """Why this one simple command asks ('' when it doesn't): its redirections, then the command."""
    rest, k = [], 0
    while k < len(words):
        w = words[k]
        if w in REDIRECTS:
            target = words[k + 1] if k + 1 < len(words) else ""
            if w in WRITES and target:
                why = _onto(target, cwd, append=w in (">>", "&>>"))
                if why:
                    return why
            k += 2
            continue
        rest.append(w)
        k += 1
    return _command(rest, cwd)


def _private(words, cwd):
    """A path the file tools would refuse (wallets, keys, browser logins: files._DENY_DIRS and
    friends) asks too: one list for both, so yes-to-all can't cat what read_file won't."""
    from . import files

    for w in words:
        w = w.split("=", 1)[1] if w.startswith("-") and "=" in w else w     # --file=~/x
        if "/" not in w and not w.startswith(("~", ".")):
            continue
        full = _full(w, cwd)
        if full != files.HOME and not full.startswith(files.HOME + os.sep):
            continue                                    # outside home: the other checks decide
        try:
            files.resolve(full)
        except files.Refused as e:
            return f"it touches a private path ({e})"
        except Exception:
            continue
    return ""


def reason(command, cwd="~", windows=False):
    """'' when the command may run under yes-to-all, else why it still asks."""
    command = str(command or "")
    cwd = os.path.expanduser(cwd)
    if SECRETS.search(command):
        return "it touches keys, passwords or Luna's logins"
    if windows:
        m = POWERSHELL.search(command)
        if m:
            return f"{m.group(0).strip()} can delete, stop, send or run something hidden"
        return "it overwrites a file" if re.search(r"(?<![>2])>(?!>|\s*\$null|\s*&)", command) else ""
    if "$(" in command or "`" in command or "<(" in command or ">(" in command:
        return "it runs a command inside the command"
    # a new line is a new command (a heredoc's body is read as commands too: it can only ask more)
    places = [os.path.normpath(cwd)]
    for line in command.splitlines() or [""]:
        segments = _segments(line)
        if segments is None:
            return "it can't be read clearly"
        for words in segments:
            for here in places:
                why = _private(words, here) or _segment(words, here)
                if why:
                    return why
            why = _moved(words, places)
            if why:
                return why
    return ""


def _moved(words, places):
    """A cd or pushd: its folder joins the places later commands are checked in. The ones before
    stay too (cd x || true, a cd in brackets), so a command asks if it would in any of them.
    Why it asks when the folder is one the line doesn't spell out, else ''."""
    i = _name(words)
    if i >= len(words) or words[i] not in ("cd", "pushd"):
        return ""
    target = next((a for a in words[i + 1:] if not a.startswith("-") or a == "-"), "~")
    if target == "-" or target.startswith("+"):
        return ""                                   # back to a folder it was in: already one of the places
    if UNSEEN.search(target):
        return f"it changes to {target}, a folder the line doesn't spell out"
    for here in list(places):
        new = _full(target, here)
        if new not in places:
            places.append(new)
    return ""
