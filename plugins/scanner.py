"""Scanning - paper on the scanner into a file, from a word.

    /scanner on       her scan tool appears
    /scanner off      it goes
    /scanner          the scanners here

One tool while it's on:
    scan_document   scans one page from the glass, or every page in the
                    document feeder, into a PDF (or a picture: a name
                    ending in .png or .jpg) in the scans folder, or where
                    the name says (~/clients/invoice.pdf)

Your own conversation asks first: the popup says where it's saved and to
put the paper in, and nothing scans until you allow it. A scheduled job
scans without asking, into its own job_write_dirs like any file it writes.
Discord and stream chat can't scan. It never overwrites: a second
receipt.pdf is saved as "receipt (2).pdf".

    Linux, macOS   SANE's scanimage. Network scanners (most printer-scanners
                   made since about 2015) are found by sane-airscan with no
                   driver. macOS: brew install sane-backends sane-airscan
    Windows        Windows' own scanning service (WIA): the glass only

Webcams show up in SANE's list as scanners: they're skipped.

    "scanner": {
        "enabled": false,
        "folder": "~/Documents/Scans",   # where scans go when the name has no folder
        "scanner": ""                    # part of a scanner's name; empty is the first one found
    }
"""
import os
import re
import shutil
import subprocess
import tempfile
import time

import config
from core import logbook, turnctx

NAME = "scanner"
SUMMARY = "scan paper from a scanner or its document feeder into a PDF or a picture"
TITLE = "Scanner"

WINDOWS = os.name == "nt"
FORMATS = {".pdf": "pdf", ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}
DPI = 300
FIND_SECONDS = 60             # network scanners take a few seconds to answer
SCAN_SECONDS = 600            # a feeder full of pages
WIA_PNG = "{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}"

_running = False


class Cant(Exception):
    """Why it can't scan, in words she can pass on as they are."""


def settings():
    s = config.plugin_settings(NAME)
    return {"folder": str(s.get("folder") or "~/Documents/Scans").strip(),
            "scanner": str(s.get("scanner") or "").strip()}


def _run(argv, timeout=FIND_SECONDS):
    env = dict(os.environ, LANG="C", LC_ALL="C")
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env,
                       stdin=subprocess.DEVNULL, errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


# ---------------------------------------------------------------------------
# Scanners
# ---------------------------------------------------------------------------
def scanners():
    """[(device, label)], webcams left out."""
    if WINDOWS:
        import win32com.client
        dm = win32com.client.Dispatch("WIA.DeviceManager")
        found = []
        for i in range(1, dm.DeviceInfos.Count + 1):
            info = dm.DeviceInfos.Item(i)
            if info.Type == 1:                          # a scanner, not a camera
                found.append((info.DeviceID, str(info.Properties("Name").Value)))
        return found
    code, out = _run(["scanimage", "-f", "%d\t%v %m\t%t%n"])
    found = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or not parts[0].strip():
            continue
        device, label, kind = parts[0].strip(), parts[1].strip(), parts[2].strip().lower()
        if device.startswith("v4l:") or "virtual" in kind or "camera" in kind or "webcam" in label.lower():
            continue
        found.append((device, label.replace("Noname ", "") or device))
    if code != 0 and not found and out.strip():
        raise Cant(f"Couldn't look for scanners: {out.strip().splitlines()[-1]}.")
    return found


def _pick():
    found = scanners()
    if not found:
        raise Cant("No scanner found. Is it switched on, and on this network or plugged in?")
    want = settings()["scanner"].lower()
    if not want:
        return found[0]
    fits = [s for s in found if want in s[0].lower() or want in s[1].lower()]
    if not fits:
        raise Cant(f'No scanner called "{settings()["scanner"]}" (plugins.scanner.scanner). '
                   f'Scanners here: {", ".join(label for _, label in found)}.')
    return fits[0]


# ---------------------------------------------------------------------------
# Where it goes
# ---------------------------------------------------------------------------
def target(name, feeder):
    """The full path to save to: in the scans folder unless the name has its own,
    .pdf unless it's a picture (a feeder's pages are always one PDF), never an
    existing file. Raises files.Refused for somewhere off limits."""
    from tools import files

    raw = str(name or "").strip() or time.strftime("scan-%Y-%m-%d-%H%M%S")
    if "/" not in raw and "\\" not in raw and not raw.startswith("~"):
        folder = settings()["folder"]
        if not os.path.isabs(folder) and not folder.startswith("~"):
            folder = os.path.join("~", folder)           # "Scans" is ~/Scans, not a folder in Luna's own
        raw = os.path.join(folder, raw)
    if raw == "~" or raw.startswith(("~/", "~\\")):     # the file tools' home, the one resolve() keeps to
        raw = files.HOME + raw[1:]
    stem, ext = os.path.splitext(raw)
    if ext.lower() not in FORMATS or (feeder and ext.lower() != ".pdf"):
        stem, ext = (raw if ext.lower() not in FORMATS else stem), ".pdf"
    full = files.resolve(stem + ext)
    base, n = os.path.splitext(full)[0], 2
    while os.path.exists(full):
        full = f"{base} ({n}){ext}"
        n += 1
    return full


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------
def _choices(device):
    """(the feeder's source name or '', the glass's or '', the resolution to ask for, the colour mode or ''),
    from what this scanner says it takes (scanimage -A)."""
    _, out = _run(["scanimage", "-d", device, "-A"])

    def values(option):           # "--source Flatbed|Automatic Document Feeder [Flatbed]": the names, spaces and all
        m = re.search(rf"--{option}\s+([^\n\[]+)", out)
        return [v.strip() for v in m.group(1).split("|")] if m else []

    sources = values("source")
    feeder = next((n for n in sources if re.search(r"adf|feeder", n, re.I) and "duplex" not in n.lower()), "")
    glass = next((n for n in sources if re.search(r"flatbed|glass|platen", n, re.I)), "")
    dpi, res = DPI, "|".join(values("resolution"))
    nums = [int(n) for n in re.findall(r"\d+", res)]
    if nums and ".." not in res and DPI not in nums:    # a list without 300 ("75|150|600dpi"); a range has it
        dpi = min(nums, key=lambda n: abs(n - DPI))
    colour = next((m for m in values("mode") if m.lower() == "color"), "")
    return feeder, glass, dpi, colour


def _scanimage(device, full, feeder):
    """Scan with SANE into full. Returns how many pages."""
    feeder_source, glass, dpi, colour = _choices(device)
    if feeder and not feeder_source:
        raise Cant("This scanner has no document feeder: put the page on the glass and ask for that.")
    fmt = FORMATS[os.path.splitext(full)[1].lower()]
    base = ["scanimage", "-d", device, f"--resolution={dpi}", f"--format={fmt}"]
    if colour:
        base.append(f"--mode={colour}")
    if not feeder:
        # the glass by name: a scanner left set to its feeder would otherwise scan from that
        argv = base + ([f"--source={glass}"] if glass else []) + [f"--output-file={full}"]
        try:
            code, out = _run(argv, timeout=SCAN_SECONDS)
        except BaseException:
            _drop(full)                                   # stopped part way: no half a page left behind
            raise
        if code != 0 or not os.path.isfile(full) or os.path.getsize(full) == 0:
            _drop(full)
            raise Cant(_why(out))
        return 1
    with tempfile.TemporaryDirectory(prefix="luna-scan-") as tmp:
        code, out = _run(base + [f"--source={feeder_source}", f"--batch={os.path.join(tmp, 'page%03d.pdf')}"],
                         timeout=SCAN_SECONDS)
        pages = sorted(f for f in os.listdir(tmp) if f.startswith("page") and os.path.getsize(os.path.join(tmp, f)))
        if not pages:
            raise Cant(_why(out, feeder=True))
        try:
            from pypdf import PdfWriter
        except ImportError:
            raise Cant("Joining the feeder's pages into one PDF needs pypdf: pip install pypdf") from None
        writer = PdfWriter()
        for p in pages:
            writer.append(os.path.join(tmp, p))
        with open(full, "wb") as f:
            writer.write(f)
        return len(pages)


def _drop(full):
    try:
        os.remove(full)
    except OSError:
        pass


def _why(out, feeder=False):
    text = out.lower()
    if "out of documents" in text or "no documents" in text or "document feeder" in text and "empty" in text:
        return "The feeder is empty: put the pages in and ask again." if feeder else \
            "The scanner says there's no paper to scan."
    if "busy" in text:
        return "The scanner is busy (another scan or a print?). Try again in a moment."
    if "jam" in text:
        return "Paper is jammed in the scanner."
    last = next((ln.strip() for ln in reversed(out.splitlines()) if ln.strip()), "no reason given")
    return f"The scanner didn't scan: {last}."


def _wia(device, full, feeder):
    """Windows' own scanning: one page from the glass."""
    if feeder:
        raise Cant("Scanning from the document feeder isn't supported on Windows yet: "
                   "put the page on the glass and ask for that.")
    import win32com.client
    dm = win32com.client.Dispatch("WIA.DeviceManager")
    info = next(dm.DeviceInfos.Item(i) for i in range(1, dm.DeviceInfos.Count + 1)
                if dm.DeviceInfos.Item(i).DeviceID == device)
    item = info.Connect().Items.Item(1)
    for prop in ("6147", "6148"):                       # horizontal and vertical resolution
        try:
            item.Properties(prop).Value = DPI
        except Exception:
            pass
    with tempfile.TemporaryDirectory(prefix="luna-scan-") as tmp:
        png = os.path.join(tmp, "page.png")
        item.Transfer(WIA_PNG).SaveFile(png)
        if full.lower().endswith(".pdf"):
            from PIL import Image
            Image.open(png).convert("RGB").save(full, resolution=DPI)
        elif full.lower().endswith(".png"):
            shutil.copyfile(png, full)
        else:
            from PIL import Image
            Image.open(png).convert("RGB").save(full, quality=90)
    return 1


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def _ask(full, label, feeder):
    from tools import files

    import ui

    title = f"scan to {files._display(full)}"
    body = ["Put the pages in the feeder, then allow." if feeder else "Put the page on the scanner's glass, then allow.",
            "",
            f"scanner: {label}",
            "saves:   " + ("a PDF" if full.lower().endswith(".pdf") else "a picture")]
    turn = turnctx.current()
    if turn.approver is not None:                         # a phone station asks on its own screen
        return bool(turn.approver("scan", title, body, False))
    return bool(ui.ask_approval(title=title, body=body, timeout=config.FILES_APPROVAL_TIMEOUT))


def _scan_document(name="", feeder=False):
    from tools import files

    turn = turnctx.current()
    feeder = str(feeder).lower() in ("true", "1", "yes")
    if turn.remote:
        return ("Scanning only works from your own conversation here or a scheduled job, "
                "not from Discord or stream chat.")
    if not files._can_write():
        return "Saving files is off (tools pane, Permissions), so scanning is too."
    try:
        full = target(name, feeder)
    except files.Refused as e:
        return f"Refused: {e}"
    if turn.job and not files._job_may_write(full):
        return (f"A scheduled job can only save scans in its job_write_dirs folders, "
                f"not {files._display(full)}.")
    try:
        device, label = _pick()
    except Cant as e:
        return str(e)
    except Exception as e:
        logbook.warn(NAME, "couldn't list scanners: %s", e)
        return f"Couldn't reach the scanning system: {e}"
    if turn.job:
        logbook.info(NAME, "job %s: scanning to %s on %s, not asked (a scheduled job)", turn.job, full, label)
    elif not _ask(full, label, feeder):
        return "The user didn't allow that - nothing scanned. Don't retry."
    os.makedirs(os.path.dirname(full), exist_ok=True)
    try:
        pages = (_wia if WINDOWS else _scanimage)(device, full, feeder)
    except Cant as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return f"The scan took longer than {SCAN_SECONDS // 60} minutes and was stopped. Nothing was saved."
    except Exception as e:
        logbook.warn(NAME, "scanning to %s failed: %s", full, e)
        return f"Couldn't scan: {type(e).__name__}: {e}"
    logbook.info(NAME, "scanned %d page(s) to %s on %s", pages, full, label)
    where = files._display(full)
    if feeder:
        return f"Scanned {pages} page{'s' if pages != 1 else ''} from the feeder to {where}."
    return f"Scanned 1 page to {where}."


def _register_tools():
    import tools

    tools.register_external(
        "scan_document",
        "Scan paper on the scanner into a file: a PDF, or a picture if the name ends in .png or .jpg. "
        "The user puts the paper in and approves in a popup: call it once and report what it says.",
        {"name": {"type": "string",
                  "description": "The file's name, like receipt.pdf. Leave it empty for a dated name."},
         "feeder": {"type": "boolean",
                    "description": "true to scan every page in the document feeder; false (the default) "
                                   "for one page on the glass."}},
        run=_scan_document, group="Scanner",
        available=running, why=lambda: "scanning is off - /scanner on",
    )


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def available():
    if WINDOWS:
        try:
            import win32com.client  # noqa: F401
            return True
        except ImportError:
            return False
    return shutil.which("scanimage") is not None


def why_unavailable():
    if available():
        return ""
    if WINDOWS:
        return "scanning on Windows needs pywin32: pip install pywin32"
    if os.uname().sysname == "Darwin":
        return "no SANE here: brew install sane-backends sane-airscan"
    return "no SANE here (scanimage): install sane-backends, and sane-airscan for network scanners"


def running():
    return _running


def start(model=None):
    global _running
    problem = why_unavailable()
    if problem:
        return False, problem
    _running = True
    return True, "scanning is on (/scanner lists the scanners)"


def stop():
    global _running
    _running = False
    return True, "scanning is off"


def status():
    lines = [f"scanner: {'on' if _running else 'off'}", f"  saves to  {settings()['folder']}"]
    if not available():
        return "\n".join(lines + [f"  {why_unavailable()}"])
    try:
        found = scanners()
    except Exception as e:
        return "\n".join(lines + [f"  couldn't look for scanners: {e}"])
    want = settings()["scanner"].lower()
    for device, label in found:
        mark = "  (plugins.scanner.scanner)" if want and (want in device.lower() or want in label.lower()) else ""
        lines.append(f"  {label}  [{device}]{mark}")
    return "\n".join(lines if found else lines + ["  no scanner found: switched on, and on this network?"])


_register_tools()
