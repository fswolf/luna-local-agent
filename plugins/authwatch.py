"""Auth watch - login and account changes on your servers, said as they happen.

    /authwatch on      starts watching, and her authwatch_status tool appears
    /authwatch off     stops
    /authwatch         every host she watches, as it is now

Watches the auth side of a machine for things that usually mean someone
got in, or is trying to: a new user, a new group, someone added to a
privileged group, an extra root account, a login from a new address, a
run of failed logins, a changed crontab or timer, or a changed sudoers
file. Everything is read-only: it looks, it does not change anything, and
it never needs your password.

Hosts live outside the repo, in ~/.config/ai-voice/authwatch.json:

    {"hosts": ["local", "ryan@192.168.0.82"]}

"local" (or an empty entry) is this computer. Anything else is an SSH
destination with key login (BatchMode, so it fails instead of asking for
a password). The first look at each host learns its baseline; after that,
only changes are said.

Successful logins are read from `last` when it is there, and from the
journal's "Accepted ... from ..." lines when it is not. Failed logins are
counted from the journal inside a window (`fail_window` minutes), so a
spike is a burst, not a lifetime total. Where the account it runs as
cannot read something, that is said rather than guessed.

In config.json under plugins.authwatch:
    every            seconds between looks, 300 by default
    fail_threshold   failed logins in one window that count as a spike, 5 by default
    fail_window      minutes a failed-login spike is counted over, 10 by default
    max_seen         addresses kept per host so an old one returning is not "new", 500 by default

What it says goes to the chat and to Discord's owners; a login from a new
address is spoken too.
"""
import json
import os
import shutil
import subprocess
import threading
import time

import config
from core import logbook

NAME = "authwatch"
SUMMARY = "watch login and account changes on servers: new users, new addresses, failed logins, cron, timer and sudo changes"
TITLE = "Auth watch"

HOSTS_FILE = os.path.expanduser("~/.config/ai-voice/authwatch.json")
LOST_AFTER = 2                # looks in a row that fail before "lost touch" is said
RUN_TIMEOUT = 60
SPOKEN = {"login"}

_running = False
_stop = threading.Event()
_thread = None
_lock = threading.Lock()
_looking = threading.Lock()   # one look at a time: the watcher and an authwatch_status call could race
_state = {}                   # host -> its last snapshot plus seen addresses and flags
_misses = {}                  # host -> looks in a row it didn't answer


class Cant(Exception):
    """A host list that can't be read, in words she can pass on."""


def settings():
    s = config.plugin_settings(NAME)
    try:
        every = max(60.0, float(s.get("every") or 300))
    except (TypeError, ValueError):
        every = 300.0
    try:
        fail_threshold = max(1, int(s.get("fail_threshold") or 5))
    except (TypeError, ValueError):
        fail_threshold = 5
    try:
        fail_window = max(1, int(s.get("fail_window") or 10))
    except (TypeError, ValueError):
        fail_window = 10
    try:
        max_seen = max(1, int(s.get("max_seen") or 500))
    except (TypeError, ValueError):
        max_seen = 500
    return {"every": every, "fail_threshold": fail_threshold,
            "fail_window": fail_window, "max_seen": max_seen}


def hosts():
    """The hosts to watch, or Cant with the path and what is wrong."""
    path = os.path.expanduser(HOSTS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise Cant(
            f"No authwatch hosts file: {path}. Make one with: "
            '{"hosts": ["local", "you@your-server"]}'
        )
    except ValueError as e:
        raise Cant(f"{path} isn't valid JSON: {e}")
    except OSError as e:
        raise Cant(f"Can't read {path}: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("hosts"), list):
        raise Cant(f'{path}: expected an object with a "hosts" list')
    seen, out = set(), []
    for raw in data["hosts"]:
        host = str(raw).strip()
        if not host or host.lower() == "local":
            host = "local"
        if host not in seen:
            seen.add(host)
            out.append(host)
    return out


def _state_file():
    return os.path.join(config.AGENT_DIR, "authwatch-state.json")


def _load_state():
    try:
        with open(_state_file(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for host, snap in data.items():
        if not isinstance(snap, dict):
            continue
        out[host] = {
            "users": {str(k): v for k, v in (snap.get("users") or {}).items()},
            "groups": list(snap.get("groups") or []),
            "members": {str(k): list(v) for k, v in (snap.get("members") or {}).items()},
            "login_ips": list(snap.get("login_ips") or []),
            "fail_ips": list(snap.get("fail_ips") or []),
            "login_ips_seen": list(snap.get("login_ips_seen") or []),
            "fail_ips_seen": list(snap.get("fail_ips_seen") or []),
            "fail_count": snap.get("fail_count"),
            "cron_hash": snap.get("cron_hash"),
            "timers_hash": snap.get("timers_hash"),
            "sudo_hash": snap.get("sudo_hash"),
            "fail_alerted": bool(snap.get("fail_alerted")),
            "errors": list(snap.get("errors") or []),
            "at": snap.get("at"),
        }
    return out


def _save_state():
    with _lock:
        data = {
            host: {
                "users": dict(snap["users"]),
                "groups": list(snap["groups"]),
                "members": {g: list(m) for g, m in snap["members"].items()},
                "login_ips": list(snap["login_ips"]),
                "fail_ips": list(snap["fail_ips"]),
                "login_ips_seen": list(snap["login_ips_seen"]),
                "fail_ips_seen": list(snap["fail_ips_seen"]),
                "fail_count": snap["fail_count"],
                "cron_hash": snap["cron_hash"],
                "timers_hash": snap["timers_hash"],
                "sudo_hash": snap["sudo_hash"],
                "fail_alerted": bool(snap.get("fail_alerted")),
                "errors": list(snap["errors"]),
                "at": snap.get("at"),
            }
            for host, snap in _state.items()
        }
    path = _state_file()
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError as e:
        logbook.warn(NAME, "couldn't save auth state: %s", e)


_SCRIPT = r"""
users=$(getent passwd 2>/dev/null || cat /etc/passwd 2>/dev/null)
printf '%s\n' "$users" | awk -F: '{ print "USERS\t" $3 "\t" $1 }'

getent group 2>/dev/null | awk -F: '{ print "GROUPS\t" $1 }'

for g in sudo wheel admin adm docker; do
  line=$(getent group "$g" 2>/dev/null) || continue
  members=$(printf '%s\n' "$line" | cut -d: -f4)
  printf '%s\n' "$members" | tr ',' '\n' | grep -v '^$' | awk -v g="$g" '{ print "MEMBER\t" g "\t" $0 }'
done

last_out=""
if command -v last >/dev/null 2>&1; then
  last_out=$(last -n 200 -a -w 2>/dev/null || true)
fi
if [ -n "$last_out" ]; then
  printf '%s\n' "$last_out" | awk '{ a = $NF; if (a ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/) { print "LOGIN\t" a } else if (a ~ /^[0-9a-fA-F:]+$/ && (a ~ /[a-fA-F]/ || a ~ /::/)) { print "LOGIN\t" a } }' | sort -u
else
  if command -v journalctl >/dev/null 2>&1; then
    journalctl -u ssh -u sshd --since=-__LOGIN_WINDOW__min -o cat 2>/dev/null \
      | sed -nE 's/.*[Aa]ccepted[^ ]* for [^ ]+ from ([^ ]+).*/\1/p' \
      | grep -E '^([0-9]{1,3}\.){3}[0-9]{1,3}$|^[0-9a-fA-F:]+$' \
      | sort -u | awk '{ print "LOGIN\t" $0 }'
  else
    printf 'ERR\tlogins unreadable (no last and no journalctl)\n'
  fi
fi

if command -v journalctl >/dev/null 2>&1; then
  jerr=$(journalctl -u ssh -u sshd --since=-__WINDOW__min -o cat 2>&1 >/dev/null)
  if echo "$jerr" | grep -q 'not seeing messages'; then
    printf 'ERR\tfailed logins unreadable (journal: need adm or systemd-journal group)\n'
  elif echo "$jerr" | grep -qi 'no journal files'; then
    printf 'ERR\tfailed logins unreadable (no journal)\n'
  else
    fails=$(journalctl -u ssh -u sshd --since=-__WINDOW__min -o cat 2>/dev/null | grep -E 'Failed password|Invalid user' || true)
    cnt=$(printf '%s\n' "$fails" | grep -Ec '.' || true)
    printf 'FAILCOUNT\t%s\n' "$cnt"
    printf '%s\n' "$fails" | sed -nE 's/.* from ([^ ]+).*/\1/p' \
      | grep -E '^([0-9]{1,3}\.){3}[0-9]{1,3}$|^[0-9a-fA-F:]+$' \
      | sort -u | awk '{ print "FAILIP\t" $0 }'
  fi
else
  printf 'ERR\tfailed logins unreadable (no journalctl)\n'
fi

{ cat /etc/crontab 2>/dev/null; for d in /etc/cron.d /etc/cron.daily /etc/cron.hourly /etc/cron.weekly /etc/cron.monthly; do [ -d "$d" ] && find "$d" -maxdepth 1 -type f -exec cat {} + 2>/dev/null; done; crontab -l 2>/dev/null; } | sha256sum | awk '{ print "CRON\t" $1 }'

if command -v systemctl >/dev/null 2>&1; then
  systemctl list-timers --all --no-legend 2>/dev/null | sha256sum | awk '{ print "TIMERS\t" $1 }'
else
  printf 'TIMERS\t\n'
fi

if [ -r /etc/sudoers ]; then
  { cat /etc/sudoers 2>/dev/null; cat /etc/sudoers.d/* 2>/dev/null; } | sha256sum | awk '{ print "SUDO\t" $1 }'
else
  printf 'SUDO_UNREADABLE\n'
fi

printf 'END\tok\n'
"""


def _run(host, script):
    if host == "local":
        argv = ["bash", "-s"]
    else:
        argv = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                "--", host, "bash", "-s"]
    try:
        result = subprocess.run(
            argv, input=script, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=RUN_TIMEOUT,
        )
    except FileNotFoundError:
        raise Cant(f"{'ssh' if host != 'local' else 'bash'} isn't installed")
    except subprocess.TimeoutExpired:
        raise Cant(f"the auth check on {host} took longer than {RUN_TIMEOUT} seconds")
    if result.returncode != 0 and not result.stdout.strip():
        why = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else f"exit {result.returncode}"
        raise Cant(f"couldn't run on {host}: {why}")
    return result.stdout or ""


def _to_int(text, default=None):
    try:
        return int(text)
    except (TypeError, ValueError):
        return default


def _parse(stdout):
    snap = {
        "users": {}, "groups": [], "members": {},
        "login_ips": [], "fail_ips": [],
        "fail_count": None, "cron_hash": None, "timers_hash": None, "sudo_hash": None,
        "errors": [],
    }
    for line in stdout.splitlines():
        if line == "END\tok":
            continue
        kind, _, rest = line.partition("\t")
        if kind == "USERS":
            uid, _, name = rest.partition("\t")
            snap["users"][name] = _to_int(uid)
        elif kind == "GROUPS":
            if rest and rest not in snap["groups"]:
                snap["groups"].append(rest)
        elif kind == "MEMBER":
            group, _, member = rest.partition("\t")
            if group and member and member not in snap["members"].setdefault(group, []):
                snap["members"][group].append(member)
        elif kind == "LOGIN":
            if rest and rest not in snap["login_ips"]:
                snap["login_ips"].append(rest)
        elif kind == "FAILCOUNT":
            snap["fail_count"] = _to_int(rest)
        elif kind == "FAILIP":
            if rest and rest not in snap["fail_ips"]:
                snap["fail_ips"].append(rest)
        elif kind == "CRON":
            snap["cron_hash"] = rest or None
        elif kind == "TIMERS":
            snap["timers_hash"] = rest or None
        elif kind == "SUDO":
            snap["sudo_hash"] = rest or None
        elif kind == "SUDO_UNREADABLE":
            snap["errors"].append("sudoers unreadable (needs root)")
        elif kind == "ERR":
            snap["errors"].append(rest)
    return snap


def changes(old, new, host, threshold):
    """[(what, text)] between two snapshots of one host. old None (the first look):
    baseline, except an extra root account, which is always said."""
    out = []
    extra_root = set()
    for name, uid in sorted(new["users"].items()):
        if uid == 0 and name != "root":
            out.append(("root", f"Extra root account {name} on {host}."))
            extra_root.add(name)
    if old is None:
        return out

    seen_login = set(old.get("login_ips_seen") or [])
    for name in sorted(new["users"]):
        if name not in old["users"] and name not in extra_root:
            out.append(("user", f"New user {name} on {host}."))
    for group in sorted(new["groups"]):
        if group not in set(old["groups"]):
            out.append(("group", f"New group {group} on {host}."))
    old_members = {g: set(m) for g, m in old.get("members", {}).items()}
    for group, members in sorted(new["members"].items()):
        for member in sorted(members):
            if member not in old_members.get(group, set()):
                out.append(("member", f"{member} added to {group} on {host}."))
    for ip in new["login_ips"]:
        if ip not in seen_login:
            out.append(("login", f"Login from a new address {ip} on {host}."))
    if new["fail_count"] is not None and new["fail_count"] >= threshold and not old.get("fail_alerted"):
        sources = " from " + ", ".join(new["fail_ips"]) if new["fail_ips"] else ""
        out.append(("fail", f"{new['fail_count']} failed logins on {host}{sources}."))
    if old.get("cron_hash") is not None and new["cron_hash"] is not None and old["cron_hash"] != new["cron_hash"]:
        out.append(("cron", f"Cron changed on {host}."))
    if old.get("timers_hash") is not None and new["timers_hash"] is not None and old["timers_hash"] != new["timers_hash"]:
        out.append(("timer", f"Systemd timers changed on {host}."))
    if old.get("sudo_hash") is not None and new["sudo_hash"] is not None and old["sudo_hash"] != new["sudo_hash"]:
        out.append(("sudo", f"Sudoers changed on {host}."))
    return out


def _cap(items, limit):
    return items[-limit:] if len(items) > limit else items


def _finalize(snap, old, threshold, max_seen):
    snap = dict(snap)
    if old is None:
        snap["fail_alerted"] = snap["fail_count"] is not None and snap["fail_count"] >= threshold
        snap["login_ips_seen"] = list(snap["login_ips"])
        snap["fail_ips_seen"] = list(snap["fail_ips"])
    else:
        flagged = bool(old.get("fail_alerted"))
        if snap["fail_count"] is not None and snap["fail_count"] >= threshold:
            flagged = True
        elif snap["fail_count"] is not None and snap["fail_count"] < threshold:
            flagged = False
        snap["fail_alerted"] = flagged
        old_seen_login = set(old.get("login_ips_seen") or [])
        snap["login_ips_seen"] = _cap(
            list(old.get("login_ips_seen") or []) + [ip for ip in snap["login_ips"] if ip not in old_seen_login],
            max_seen,
        )
        old_seen_fail = set(old.get("fail_ips_seen") or [])
        snap["fail_ips_seen"] = _cap(
            list(old.get("fail_ips_seen") or []) + [ip for ip in snap["fail_ips"] if ip not in old_seen_fail],
            max_seen,
        )
    snap["at"] = time.time()
    return snap


def _tell(what, text):
    logbook.info(NAME, text)
    try:
        import ui
        ui.add_message("system", text)
    except Exception:
        pass
    try:
        from plugins import discord
        discord.tell_owners(text)
    except Exception:
        pass
    if what in SPOKEN:
        try:
            from voice.speech import speak
            speak(text)
        except Exception:
            pass


def _miss(host, reason, tell):
    with _lock:
        _misses[host] = _misses.get(host, 0) + 1
        lost_now = _misses[host] == LOST_AFTER
    if lost_now and tell:
        _tell("lost", f"Lost touch with {host} for auth checks: {reason}")


def look(tell=True):
    """One look at every host; changes said. Returns {host: snapshot or error text}."""
    with _looking:
        return _look(tell)


def _look(tell):
    window = settings()["fail_window"]
    login_window = max(window, (int(settings()["every"]) + 59) // 60)
    threshold = settings()["fail_threshold"]
    max_seen = settings()["max_seen"]
    script = (_SCRIPT.replace("__WINDOW__", str(window))
                   .replace("__LOGIN_WINDOW__", str(login_window)))
    seen = {}
    for host in hosts():
        try:
            stdout = _run(host, script)
        except Cant as error:
            seen[host] = str(error)
            _miss(host, str(error), tell)
            continue
        if not stdout.rstrip().endswith("END\tok"):
            seen[host] = "incomplete output (the session may have dropped)"
            _miss(host, "incomplete output", tell)
            continue
        snap = _parse(stdout)
        with _lock:
            old = _state.get(host)
        for what, text in changes(old, snap, host, threshold):
            if tell:
                _tell(what, text)
        snap = _finalize(snap, old, threshold, max_seen)
        with _lock:
            back_now = _misses.get(host, 0) >= LOST_AFTER
            _state[host] = snap
            _misses[host] = 0
        if back_now and tell:
            _tell("found", f"Back in touch with {host} for auth checks.")
        seen[host] = snap
    _save_state()
    return seen


def _took(seconds):
    if seconds < 90:
        return f"{seconds:.0f} seconds"
    if seconds < 5400:
        return f"{seconds / 60:.0f} minutes"
    return f"{seconds / 3600:.1f} hours"


def describe(host, snap):
    parts = [
        f"users {len(snap['users'])}",
        f"groups {len(snap['groups'])}",
        f"login addresses seen {len(snap.get('login_ips_seen') or [])}",
    ]
    if snap["fail_count"] is not None:
        parts.append(f"failed logins {snap['fail_count']}")
    for err in snap["errors"]:
        if err not in parts:
            parts.append(err)
    if snap["fail_count"] is None and not any("failed logins" in e for e in snap["errors"]):
        parts.append("failed logins unreadable")
    age = time.time() - (snap.get("at") or time.time())
    parts.append(f"looked {_took(age)} ago")
    return f"{host}: " + ", ".join(parts) + "."


# ---------------------------------------------------------------------------
# The tool, the situation line, the watcher
# ---------------------------------------------------------------------------
def _authwatch_status():
    try:
        all_hosts = hosts()
    except Cant as error:
        return str(error)
    if not all_hosts:
        return (f"No hosts to watch. Make {HOSTS_FILE} with: "
                '{"hosts": ["local", "you@your-server"]}')
    with _lock:
        states = dict(_state)
        misses = dict(_misses)
    lines = []
    for host in all_hosts:
        if misses.get(host, 0) >= LOST_AFTER:
            lines.append(f"{host}: lost touch for auth checks.")
            continue
        snap = states.get(host)
        lines.append(describe(host, snap) if snap is not None else
                     f"{host}: no data yet (the first look has not finished).")
    return "\n".join(lines)


def prompt_line(private=True):
    """While a host can't be reached, so she knows mid-conversation. Nothing otherwise."""
    with _lock:
        lost = [host for host, misses in _misses.items() if misses >= LOST_AFTER]
    if not lost:
        return ""
    return "Auth checks can't reach: " + ", ".join(sorted(lost)) + ".\n"


def _loop():
    while not _stop.is_set():
        try:
            look()
        except Exception:
            logbook.exception(NAME, "auth checks failed")
        _stop.wait(settings()["every"])


def _register_tools():
    import tools

    tools.register_external(
        "authwatch_status",
        "The login and account changes the user watches on their servers: new users, new groups, an extra "
        "root account, someone added to a privileged group, a login from a new address, failed logins, and "
        "cron, timer or sudoers changes. For \"anything odd in the logs?\" or \"any new users on the server?\".",
        {}, run=_authwatch_status, group="Auth watch",
        available=running, why=lambda: "authwatch is off - /authwatch on",
        outside=True,
    )


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def available():
    return bool(shutil.which("ssh") or shutil.which("bash"))


def why_unavailable():
    return "" if available() else "neither ssh nor bash is available"


def running():
    return _running


def start(model=None):
    global _running, _thread, _state, _misses
    try:
        all_hosts = hosts()
    except Cant as error:
        return False, str(error)
    with _lock:
        _state = _load_state()
        _misses = {}
    _stop.clear()
    _running = True
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True, name="authwatch")
        _thread.start()
    if not all_hosts:
        return True, f"authwatch is on, but no hosts: {HOSTS_FILE}"
    return True, f"watching {', '.join(all_hosts)}"


def stop():
    global _running
    _running = False
    _stop.set()
    return True, "authwatch is off"


def status():
    lines = [f"authwatch: {'on' if _running else 'off'}"]
    try:
        all_hosts = hosts()
    except Cant as error:
        return "\n".join(lines + [f"  {error}"])
    if not all_hosts:
        return "\n".join(lines + [f"  no hosts: {HOSTS_FILE}"])
    for host in all_hosts:
        lines.append(f"  {host}")
    return "\n".join(lines)


_register_tools()
