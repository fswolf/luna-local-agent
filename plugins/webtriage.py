"""Read-only webtriage of a web app's own files on a server.

    /webtriage on        the webtriage_scan tool appears
    /webtriage off       it goes
    /webtriage           the configured targets

Targets live outside the repo, in ~/.config/luna/webtriage.json:

    {"targets": {
        "client-site": {"host": "you@server.example",
                        "root": "/var/www/site",
                        "logs": ["/var/log/apache2/access.log",
                                 "/var/log/apache2/error.log"]},
        "local-site":  {"root": "~/public_html"}
    }}

host is optional: without it the root is on this computer. Everything
here is read-only: find, grep, git status and reading logs. Nothing is
written, restarted or changed.

One tool while it is on:
    webtriage_scan   target (empty lists the targets), names, terms, since

names are file name globs like q*.php, terms are short literal strings
from a report or log, and since is a time passed to find -newermt like
"2026-12-25 00:00" or "24 hours ago". With no indicators it still does
a generic sweep: suspicious PHP constructs, PHP files in upload/cache
directories, common webshell names, world-writable files and git
working-tree changes.

Targets are outside the repo because client hostnames and paths are
not for GitHub. The check is a fast read, not a forensic examination:
it only finds what is still there and readable, and it says what it
could not check. The file checks assume a Linux host (GNU find's -printf
and -newermt); on another system the file list and the "since" window
come back empty and the report says so.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import time

import config
from core import logbook

NAME = "webtriage"
SUMMARY = "read-only checks inside a web app: indicators, suspicious PHP, logs, changes"
TITLE = "Webtriage"

TARGETS_FILE = config.user_file("webtriage.json")
MAX_LINES = 200
SECTION_TIMEOUT = 45
SCAN_TIMEOUT = 240
MAX_INDICATORS = 30
MAX_INDICATOR_CHARS = 200

_running = False


class Cant(Exception):
    """A reason a scan cannot run, in words the model can pass on."""


def available():
    return bool(shutil.which("ssh") or shutil.which("bash"))


def why_unavailable():
    return "" if available() else "neither ssh nor bash is available"


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------
def targets():
    """The configured targets, or Cant with the path and what is wrong."""
    path = os.path.expanduser(TARGETS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise Cant(
            f"No webtriage targets file: {path}. Make one with: "
            '{"targets": {"my-site": {"host": "you@server", "root": "/var/www/my-site", '
            '"logs": ["/var/log/apache2/access.log"]}}}'
        )
    except ValueError as e:
        raise Cant(f"{path} isn't valid JSON: {e}")
    except OSError as e:
        raise Cant(f"Can't read {path}: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("targets"), dict):
        raise Cant(f'{path}: expected an object with a "targets" object')
    out = {}
    for name, raw in data["targets"].items():
        if not isinstance(raw, dict):
            raise Cant(f'{path}: target "{name}" isn\'t an object')
        root = str(raw.get("root") or "").strip()
        if not root:
            raise Cant(f'{path}: target "{name}" needs a "root" directory')
        host = str(raw.get("host") or "").strip()
        port = raw.get("port")
        if port is not None:
            try:
                port = int(port)
            except (TypeError, ValueError):
                raise Cant(f'{path}: target "{name}" has a bad port')
            if not 0 < port < 65536:
                raise Cant(f'{path}: target "{name}" has a bad port')
        logs = raw.get("logs") or []
        if isinstance(logs, str):
            logs = [logs]
        if not isinstance(logs, list) or not all(isinstance(x, str) for x in logs):
            raise Cant(f'{path}: target "{name}" logs must be a list of paths')
        out[str(name)] = {
            "host": host,
            "root": root,
            "logs": [x for x in logs if x.strip()],
            "port": port,
        }
    return out


def _targets_text(all_targets):
    lines = [f"Configured webtriage targets ({TARGETS_FILE}):"]
    for name in sorted(all_targets):
        spec = all_targets[name]
        where = spec["host"] or "this computer"
        logs = f", {len(spec['logs'])} log file(s)" if spec["logs"] else ""
        lines.append(f"  {name}: {where}, root {spec['root']}{logs}")
    if not all_targets:
        lines.append("  none configured")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Running the scan
# ---------------------------------------------------------------------------
def _path_expr(path):
    """A shell expression for a path, so ~ works locally and over ssh."""
    text = str(path)
    if text == "~":
        return '"$HOME"'
    if text.startswith("~/"):
        return '"$HOME"/' + shlex.quote(text[2:])
    return shlex.quote(text)


def _setup(spec, names, terms, since):
    lines = ["ROOT=" + _path_expr(spec["root"])]
    lines.append("SINCE=" + (shlex.quote(since) if since else "''"))
    lines.append("NAMES=(" + " ".join(shlex.quote(n) for n in names) + ")")
    lines.append("TERMS=(" + " ".join(shlex.quote(t) for t in terms) + ")")
    lines.append("LOGS=(" + " ".join(_path_expr(p) for p in spec["logs"]) + ")")
    return "\n".join(lines)


_SCRIPT = r"""
if [ ! -d "$ROOT" ]; then
  printf 'ROOT_MISSING\t%s\n' "$ROOT"
  exit 0
fi
if ! cd "$ROOT" 2>/dev/null; then
  printf 'ROOT_UNREADABLE\t%s\n' "$ROOT"
  exit 0
fi

tmo() {
  if command -v timeout >/dev/null 2>&1; then
    timeout __SECONDS__ "$@"
  else
    "$@"
  fi
}

FOUND_NAMES=()
for n in "${NAMES[@]}"; do
  while IFS=$'\t' read -r tag f sz ts; do
    printf '%s\t%s\t%s\t%s\n' "$tag" "$f" "$sz" "$ts"
    FOUND_NAMES+=("$(basename "$f")")
  done < <(tmo find . -type f -name "$n" -printf 'NAMES\t%P\t%s\t%T@\n' 2>/dev/null | head -n __MAX__)
done

tmo find . -type f \
  \( -iname 'c99.php' -o -iname 'r57.php' -o -iname 'wso.php' -o -iname 'webshell.php' \
     -o -iname 'phpspy.php' -o -iname 'b374k.php' -o -iname 'shell.php' -o -iname 'cmd.php' \) \
  -printf 'SHELLNAME\t%P\t%s\t%T@\n' 2>/dev/null | head -n __MAX__

tmo find . -type f \
  \( -iname '*.php' -o -iname '*.phtml' -o -iname '*.phar' -o -iname '*.pht' -o -iname '*.php[0-9]' \) \
  \( -ipath '*/upload/*' -o -ipath '*/uploads/*' -o -ipath '*/cache/*' -o -ipath '*/tmp/*' \
     -o -ipath '*/temp/*' -o -ipath '*/files/*' -o -ipath '*/media/*' -o -ipath '*/storage/*' \
     -o -ipath '*/attachments/*' -o -ipath '*/avatars/*' -o -ipath '*/images/*' \) \
  -printf 'UPLOAD\t%P\t%s\t%T@\n' 2>/dev/null | head -n __MAX__

HIGH='<\?=[[:space:]]*\$_(POST|GET|REQUEST|COOKIE|SERVER)[[:space:]]*\[|<\?php[[:space:]]+(eval|assert|system|shell_exec|passthru|popen|exec)[[:space:]]*\([[:space:]]*\$_(POST|GET|REQUEST|COOKIE)|preg_replace[[:space:]]*\([^)]*/e|create_function[[:space:]]*\('
LOW='(^|[^[:alnum:]_>-])(eval|base64_decode|gzinflate|exec|system)[[:space:]]*\('
tmo grep -rInI -m 1 -E "$HIGH" --include='*.php' --exclude-dir=.git "$ROOT" 2>/dev/null \
  | head -n __MAX__ | awk '{ print "PHPHIGH\t" $0 }'
tmo grep -rInI -m 1 -E "$LOW" --include='*.php' --exclude-dir=.git "$ROOT" 2>/dev/null \
  | head -n __MAX__ | awk '{ print "PHPLOW\t" $0 }'

if [ ${#TERMS[@]} -gt 0 ]; then
  TA=()
  for t in "${TERMS[@]}"; do TA+=(-e "$t"); done
  tmo grep -rInI -F "${TA[@]}" --exclude-dir=.git "$ROOT" 2>/dev/null \
    | head -n __MAX__ | awk '{ print "TERMS\t" $0 }'
fi

if [ -n "$SINCE" ]; then
  tmo find . -type f -newermt "$SINCE" -printf 'RECENT\t%P\t%s\t%T@\n' 2>/dev/null | head -n __MAX__
fi

LA=()
for t in "${TERMS[@]}"; do LA+=(-e "$t"); done
for n in "${FOUND_NAMES[@]}"; do LA+=(-e "$n"); done
NA=()
for n in "${NAMES[@]}"; do
  rx=$(printf '%s' "$n" | sed 's/\./\\./g; s/\*/.*/g; s/?/./g')
  NA+=(-e "$rx")
done
for log in "${LOGS[@]}"; do
  if [ ! -e "$log" ]; then printf 'LOG_MISSING\t%s\n' "$log"; continue; fi
  if [ ! -r "$log" ]; then printf 'LOG_UNREADABLE\t%s\n' "$log"; continue; fi
  [ ${#LA[@]} -eq 0 ] && [ ${#NA[@]} -eq 0 ] && continue
  if [ ${#LA[@]} -gt 0 ]; then
    tmo grep -anF "${LA[@]}" -- "$log" 2>/dev/null | tail -n 60 \
      | awk -v p="$log" '{ print "LOG\t" p "\t" $0 }'
  fi
  if [ ${#NA[@]} -gt 0 ]; then
    tmo grep -anE "${NA[@]}" -- "$log" 2>/dev/null | tail -n 60 \
      | awk -v p="$log" '{ print "LOG\t" p "\t" $0 }'
  fi
done

if command -v git >/dev/null 2>&1 && git -C . rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git -C . log -1 --format='%h %s' 2>/dev/null | awk '{ print "GIT_HEAD\t" $0 }'
  git -C . status --porcelain --untracked-files=normal 2>/dev/null | head -n __MAX__ \
    | awk '{ print "GIT\t" $0 }'
else
  printf 'NOGIT\n'
fi

tmo find . -xdev -type f -perm -0002 -printf 'WW\t%P\t%m\t%T@\n' 2>/dev/null | head -n 100

printf 'DONE\n'
"""


def _run(spec, script):
    if spec["host"]:
        argv = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
        if spec.get("port"):
            argv += ["-p", str(spec["port"])]
        argv += ["--", spec["host"], "bash", "-s"]
    else:
        argv = ["bash", "-s"]
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise Cant(f"{'ssh' if spec['host'] else 'bash'} isn't installed")
    try:
        out, err = proc.communicate(input=script.encode("utf-8"), timeout=SCAN_TIMEOUT)
        return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return 124, (out or b"").decode("utf-8", "replace"), (err or b"").decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# Turning the output into a report
# ---------------------------------------------------------------------------
def _bytes(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return str(n)
    if n < 1024:
        return f"{int(n)} B"
    for unit in ("KB", "MB", "GB"):
        n /= 1024.0
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
    return f"{n:.1f} GB"


def _when(epoch):
    try:
        return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(float(epoch)))
    except (TypeError, ValueError, OSError):
        return "?"


def _short(text, limit=300):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _file_row(rest):
    parts = rest.rsplit("\t", 2)
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    return rest, "?", "?"


def _grep_row(rest):
    parts = rest.split(":", 2)
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    return rest, "?", ""


def _which(items, text):
    for item in items:
        if item and item in (text or ""):
            return item
    return ""


def _under(root, path):
    text = str(path)
    if not text or text.startswith("/"):
        return text
    return str(root).rstrip("/") + "/" + text


def _report(name, spec, names, terms, since, rc, out, err):
    sections = {}
    for raw in out.splitlines():
        kind, _, rest = raw.partition("\t")
        sections.setdefault(kind, []).append(rest)

    if sections.get("ROOT_MISSING"):
        return f'webtriage: target "{name}": root {sections["ROOT_MISSING"][0]} is not a directory.'
    if sections.get("ROOT_UNREADABLE"):
        return f'webtriage: target "{name}": couldn\'t enter root {sections["ROOT_UNREADABLE"][0]} (permissions?).'
    if rc != 0 and not out.strip():
        why = " | ".join(line.strip() for line in err.splitlines()[:3] if line.strip()) or f"exit {rc}"
        return f"webtriage: couldn't run on {spec['host'] or 'this computer'}: {why}"

    complete = "DONE" in sections
    high, med, low, info, ok = [], [], [], [], []
    seen = set()

    def add(bucket, text):
        if text in seen:
            return
        seen.add(text)
        bucket.append(text)

    found_paths = []
    for rest in sections.get("NAMES", []):
        path, size, ts = _file_row(rest)
        path = _under(spec["root"], path)
        found_paths.append(path)
        add(high, f"file matches an indicator name: {path} ({_bytes(size)}, {_when(ts)})")
    if complete and names and not sections.get("NAMES"):
        add(ok, "no files matched the indicator names")

    for rest in sections.get("SHELLNAME", []):
        path, size, ts = _file_row(rest)
        path = _under(spec["root"], path)
        add(med, f"common webshell filename: {path} ({_bytes(size)}, {_when(ts)})")

    for rest in sections.get("UPLOAD", []):
        path, size, ts = _file_row(rest)
        path = _under(spec["root"], path)
        add(med, f"PHP file in an upload/cache/temp directory: {path} ({_bytes(size)}, {_when(ts)})")
    if complete and not sections.get("UPLOAD"):
        add(ok, "no PHP files in upload/cache/temp directories")

    for rest in sections.get("PHPHIGH", []):
        path, line, text = _grep_row(rest)
        add(high, f"short webshell pattern: {path}:{line}: {_short(text)}")
    if complete and not sections.get("PHPHIGH"):
        add(ok, "no short webshell patterns found")
    for rest in sections.get("PHPLOW", []):
        path, line, text = _grep_row(rest)
        add(low, f"suspicious PHP construct (heuristic): {path}:{line}: {_short(text)}")
    if complete and not sections.get("PHPLOW"):
        add(ok, "no suspicious PHP constructs found (heuristic)")

    log_terms = list(terms) + list(names) + [os.path.basename(p) for p in found_paths]
    for rest in sections.get("TERMS", []):
        path, line, text = _grep_row(rest)
        which = _which(terms, text)
        label = f' contains indicator "{_short(which, 60)}"' if which else " contains an indicator"
        add(high, f"file{label}: {path}:{line}: {_short(text)}")
    if complete and terms and not sections.get("TERMS"):
        add(ok, "no files contained the indicator terms")

    for rest in sections.get("LOG", []):
        logpath, _, line = rest.partition("\t")
        num, _, text = line.partition(":")
        which = _which(log_terms, text)
        label = f' matches indicator "{_short(which, 60)}"' if which else " matches an indicator"
        add(high, f"log{label}: {logpath}:{num}: {_short(text)}")
    for rest in sections.get("LOG_MISSING", []):
        add(info, f"log not found: {rest}")
    for rest in sections.get("LOG_UNREADABLE", []):
        add(info, f"log not readable (needs adm/sudo?): {rest}")
    if complete and spec["logs"] and (terms or names) and not sections.get("LOG"):
        add(ok, "no log lines matched the indicators")
    if not spec["logs"]:
        add(info, "no logs configured for this target")

    for rest in sections.get("RECENT", []):
        path, size, ts = _file_row(rest)
        path = _under(spec["root"], path)
        add(info, f'modified since "{since}": {path} ({_bytes(size)}, {_when(ts)})')
    if complete and since and not sections.get("RECENT"):
        add(ok, f'no files modified since "{since}"')

    for rest in sections.get("GIT_HEAD", []):
        add(info, f"git HEAD: {_short(rest, 200)}")
    for rest in sections.get("GIT", []):
        add(info, f"git status: {_short(rest, 200)}")
    if complete and "GIT" not in sections and "GIT_HEAD" in sections:
        add(ok, "git working tree is clean")
    if "NOGIT" in sections:
        add(info, "no git repository under root: no working-tree change list")

    for rest in sections.get("WW", []):
        path, mode, ts = _file_row(rest)
        path = _under(spec["root"], path)
        add(low, f"world-writable file: {path} (mode {mode}, {_when(ts)})")
    if complete and not sections.get("WW"):
        add(ok, "no world-writable files found")

    if not complete:
        add(info, "the scan was cut short (ssh dropped, timed out, or errored): what is here is partial, not a clean bill of health")
    if rc == 124:
        add(info, f"the scan ran past {SCAN_TIMEOUT} seconds and was stopped; the output above is partial")
    elif rc != 0:
        add(info, f"scan command exited {rc}")

    caps = [kind for kind in ("NAMES", "SHELLNAME", "UPLOAD", "PHPCODE", "TERMS", "RECENT", "GIT")
            if len(sections.get(kind, [])) >= MAX_LINES]
    if caps:
        add(info, f"one or more result lists hit the {MAX_LINES}-line cap; narrow the scan")

    for line in err.splitlines()[:5]:
        line = line.strip()
        if line:
            add(info, f"scan message: {_short(line, 200)}")

    add(info, "quick read, not a forensic examination: only what is still there and readable")

    lines = [
        f"== webtriage: {name} ({spec['host'] or 'this computer'}, root {spec['root']})",
        f"== read-only scan, {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}",
    ]
    given = []
    if names:
        given.append("names: " + ", ".join(names))
    if terms:
        given.append("terms: " + ", ".join(_short(t, 60) for t in terms))
    if since:
        given.append(f"since: {since}")
    lines.append("== indicators: " + ("; ".join(given) if given else "none given (generic sweep only)"))
    for label, bucket in (("HIGH", high), ("MED", med), ("LOW", low), ("INFO", info), ("OK", ok)):
        for text in bucket:
            lines.append(f"[{label}] {text}")
    lines.append(f"== summary: {len(high)} high, {len(med)} medium, {len(low)} low")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def _indicator_list(value, label):
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise Cant(f"{label} must be a list of strings")
    out = []
    for raw in value:
        if not isinstance(raw, str):
            raise Cant(f"{label} must be strings")
        text = raw.strip()
        if not text:
            continue
        if "\n" in text or "\r" in text:
            raise Cant(f"{label} must be single-line strings")
        if len(text) > MAX_INDICATOR_CHARS:
            raise Cant(
                f"each entry in {label} must be at most {MAX_INDICATOR_CHARS} characters; "
                f"use a short fragment (got {len(text)})"
            )
        if text not in out:
            out.append(text)
    if len(out) > MAX_INDICATORS:
        raise Cant(f"give at most {MAX_INDICATORS} entries in {label}")
    return out


def _scan(target="", names=None, terms=None, since=""):
    try:
        all_targets = targets()
    except Cant as e:
        return str(e)
    target = str(target or "").strip()
    if not target:
        return _targets_text(all_targets)
    spec = all_targets.get(target)
    if spec is None:
        known = ", ".join(sorted(all_targets)) or "none configured"
        return f'No webtriage target called "{target}". Configured: {known}.'
    try:
        names = _indicator_list(names, "names")
        terms = _indicator_list(terms, "terms")
    except Cant as e:
        return str(e)
    since = str(since or "").strip()
    if len(since) > MAX_INDICATOR_CHARS or "\n" in since or "\r" in since:
        return "since must be one short line, like 2026-12-25 00:00 or 24 hours ago"
    script = _setup(spec, names, terms, since) + "\n" + _SCRIPT.replace(
        "__SECONDS__", str(SECTION_TIMEOUT)
    ).replace("__MAX__", str(MAX_LINES))
    try:
        rc, out, err = _run(spec, script)
    except Cant as e:
        return str(e)
    text = _report(target, spec, names, terms, since, rc, out, err)
    if text.startswith("== "):
        logbook.info(
            NAME, "scanned %s: %d high, %d medium",
            target, text.count("[HIGH]"), text.count("[MED]"),
        )
    return text


def _register_tools():
    import tools

    tools.register_external(
        "webtriage_scan",
        "Read-only check inside a web app's directory on a configured server. Looks for file name and text "
        "indicators you give it (taken from a report or log), suspicious PHP constructs, PHP files in "
        "upload/cache/temp directories, files changed since a time, log lines matching the indicators and "
        "git working-tree changes. Give a target name, or leave target empty to list the targets. Pass "
        "specific values: names are globs like q*.php or exact filenames, terms are short literal strings "
        "like objattr= or ModelMeta. Everything is read; nothing is changed. Call it once and report what "
        "it found and what it could not check.",
        {
            "target": {
                "type": "string",
                "description": "A target name from the webtriage targets file. Leave empty to list the targets.",
            },
            "names": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional file name globs like q*.php, or exact filenames from a log.",
            },
            "terms": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional short literal strings to find in files and logs: payload markers, "
                               "commands, exact planted filenames. Not whole log lines.",
            },
            "since": {
                "type": "string",
                "description": "Optional recent-files filter, like 2026-12-25 00:00 or 24 hours ago.",
            },
        },
        run=_scan,
        group="Webtriage",
        available=running,
        why=lambda: "webtriage is off - /webtriage on",
        outside=True,
        looks=True,
    )


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def running():
    return _running


def start(model=None):
    global _running
    problem = why_unavailable()
    if problem:
        return False, problem
    _running = True
    try:
        count = len(targets())
    except Cant:
        count = 0
    if count:
        return True, f"webtriage is on: webtriage_scan, {count} target(s)"
    return True, f"webtriage is on: webtriage_scan; configure targets in {TARGETS_FILE}"


def stop():
    global _running
    _running = False
    return True, "webtriage is off"


def status():
    lines = [f"webtriage: {'on' if _running else 'off'}", f"  targets file  {TARGETS_FILE}"]
    try:
        all_targets = targets()
    except Cant as e:
        return "\n".join(lines + [f"  {e}"])
    if not all_targets:
        return "\n".join(lines + ["  no targets configured"])
    for name in sorted(all_targets):
        spec = all_targets[name]
        logs = f"  logs {len(spec['logs'])}" if spec["logs"] else ""
        lines.append(f"  {name}  {spec['host'] or 'this computer'}  root {spec['root']}{logs}")
    return "\n".join(lines)


_register_tools()
