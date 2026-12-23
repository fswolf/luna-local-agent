"""Which commands still ask when you've said yes to all (tools/shell.py).

"Yes to all commands this session" is for watching the model work without
pressing yes on every `ls` and test run. It never covers a command that
deletes, overwrites, stops or uninstalls something, uses the network,
runs code that isn't on the line, writes where code runs later (shell
startup files, ~/.config, ~/.local, Luna's own folder), or touches keys
and passwords. Those keep asking, every time.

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
    if name == "git" and re.search(r"(?<![\w-])(reset\s+--hard|clean\b|push\b|checkout\s+(--|\.)|restore\b"
                                   r"|branch\s+-D|stash\s+(drop|clear)\b|rebase\b|filter-branch|filter-repo|rm\b"
                                   r"|clone\b|pull\b|fetch\b|config\s+--(global|system))",
                                   flags):
        return "git can throw work away, use the network, or change your settings"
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
    if name in ("apt", "apt-get", "dnf", "yum", "pacman", "zypper", "pip", "pip3", "npm", "pnpm", "yarn",
                "flatpak", "snap", "cargo", "brew", "gem", "pipx", "uv", "go") and \
            re.search(r"(\b(install|add|update|upgrade|get|sync|ci)\b|(^|\s)-S)", flags):
        return f"{name} downloads and installs code"
    if name in ("eval", "source", "."):
        return f"{name} runs code that isn't on the line"
    if name == "base64" and re.search(r"(^|\s)(-d|--decode)\b", flags):
        return "base64 decodes something hidden"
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


def _private(command, cwd):
    """A path the file tools would refuse (wallets, keys, browser logins: files._DENY_DIRS and
    friends) asks too: one list for both, so yes-to-all can't cat what read_file won't."""
    from . import files

    for line in command.splitlines():
        for words in _segments(line) or []:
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
    private = _private(command, cwd)
    if private:
        return private
    # a new line is a new command (a heredoc's body is read as commands too: it can only ask more)
    for line in command.splitlines() or [""]:
        segments = _segments(line)
        if segments is None:
            return "it can't be read clearly"
        for words in segments:
            why = _segment(words, cwd)
            if why:
                return why
    return ""
