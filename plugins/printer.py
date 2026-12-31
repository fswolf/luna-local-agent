"""Printing - a whole file, on a printer, from a word.

    /printer on       her print tool appears
    /printer off      it goes
    /printer          the printers here, and which is the usual one

One tool while it's on:
    print_file   prints the file at a path, all of it, on the usual printer
                 or one named. She finds the file first (search_files) when
                 you only give its name.

Your own conversation asks first, every time: a popup with the file and the
printer (no "yes to all" covers it). A scheduled job prints without asking:
you said yes when you scheduled it. Discord and stream chat can't print.

How a file gets to the printer depends on the computer:

    Linux, macOS   CUPS (lp): PDF, images and text as they are; Word, Excel,
                   PowerPoint and LibreOffice files made into a PDF by
                   LibreOffice first; web pages (.html) by Chrome or Chromium
                   (else LibreOffice)
    Windows        PDF and images drawn on the printer here (pypdfium2,
                   pywin32: Edge, often the PDF app, ignores print commands);
                   text through Notepad; web pages made into a PDF by Edge;
                   anything else by the program that owns the file type

After sending, it reads the print queue back, so "printed" is never said of
a job sitting behind a paused or out-of-paper printer.

    "printer": {
        "enabled": false,
        "printer": ""        # the printer to use; empty is the computer's usual one
    }
"""
import os
import re
import shutil
import subprocess
import tempfile

import config
from core import logbook, turnctx

NAME = "printer"
SUMMARY = "print a whole file (PDF, Word, text, images, web pages) on a printer"
TITLE = "Printer"

WINDOWS = os.name == "nt"
PDF = (".pdf",)
IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp")
TEXT = (".txt", ".text", ".log", ".md", ".markdown", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml",
        ".ini", ".conf", ".cfg", ".py", ".sh", ".js", ".php", ".lua", ".c", ".h", ".cpp", ".rs", ".go",
        ".java", ".sql", ".css")
OFFICE = (".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp")
WEB = (".html", ".htm")
CONVERT_SECONDS = 120         # a big Word file into a PDF

_running = False


class Cant(Exception):
    """Why it can't be printed, in words she can pass on as they are."""


def settings():
    return {"printer": str(config.plugin_settings(NAME).get("printer") or "").strip()}


def _run(argv, timeout=30):
    env = dict(os.environ, LANG="C", LC_ALL="C")      # lpstat's words, not a translation of them
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env,
                       stdin=subprocess.DEVNULL, errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


# ---------------------------------------------------------------------------
# Printers
# ---------------------------------------------------------------------------
def printers():
    """(names, the usual one or '')."""
    if WINDOWS:
        import win32print
        flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
        names = [p[2] for p in win32print.EnumPrinters(flags)]
        try:
            usual = win32print.GetDefaultPrinter()
        except Exception:
            usual = ""
        return names, usual
    code, out = _run(["lpstat", "-e"])
    names = [ln.strip() for ln in out.splitlines() if ln.strip() and " " not in ln.strip()]
    if code != 0 and not names:          # cupsd stopped: not "no printers", which would send you looking for one
        first = next((ln.strip() for ln in out.splitlines() if ln.strip()), f"lpstat failed ({code})")
        raise Cant(f"The print system (CUPS) isn't answering: {first}.")
    _, out = _run(["lpstat", "-d"])
    m = re.search(r"system default destination:\s*(\S+)", out)
    return names, (m.group(1) if m else "")


def _pick(asked):
    """The printer to use: the one asked for, the setting's, else the computer's usual one."""
    names, usual = printers()
    if not names:
        raise Cant("No printers are set up on this computer.")
    want = str(asked or "").strip() or settings()["printer"]
    if not want:
        return (usual or names[0]), usual
    exact = [n for n in names if n.lower() == want.lower()]
    part = [n for n in names if want.lower() in n.lower()]
    if exact or len(part) == 1:
        return (exact or part)[0], usual
    shown = ", ".join(n + (" (the usual one)" if n == usual else "") for n in names)
    where = "" if str(asked or "").strip() else " (plugins.printer.printer)"
    if part:                             # "HP" with an HP_Laser and an HP_Color: never a guess
        raise Cant(f'"{want}" could be more than one printer: {", ".join(part)}. Say which.')
    raise Cant(f'No printer called "{want}"{where}. Printers here: {shown}.')


# ---------------------------------------------------------------------------
# Getting a file into something the printer takes
# ---------------------------------------------------------------------------
def _soffice():
    found = shutil.which("soffice") or shutil.which("libreoffice")
    mac = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    return found or (mac if os.path.exists(mac) else "")


def _browser():
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "microsoft-edge",
                 "msedge"):
        if shutil.which(name):
            return shutil.which(name)
    for path in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 "/Applications/Chromium.app/Contents/MacOS/Chromium",
                 r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(path):
            return path
    return ""


def _office_pdf(full, out_dir, web=False):
    """A PDF of a Word, Excel, PowerPoint or LibreOffice file (or a web page), by LibreOffice."""
    soffice = _soffice()
    if not soffice:
        raise Cant(f"Can't print {_ext(full)} files here: they need LibreOffice, which isn't installed.")
    profile = "file://" + os.path.join(out_dir, "profile")       # its own, so an open LibreOffice doesn't block it
    to = "pdf:writer_web_pdf_Export" if web else "pdf"
    _run([soffice, f"-env:UserInstallation={profile}", "--headless", "--convert-to", to, "--outdir", out_dir, full],
         timeout=CONVERT_SECONDS)
    pdf = os.path.join(out_dir, os.path.splitext(os.path.basename(full))[0] + ".pdf")
    if not os.path.isfile(pdf):
        raise Cant(f"LibreOffice couldn't turn {os.path.basename(full)} into something printable.")
    return pdf


def _page_pdf(full, out_dir):
    """A PDF of a web page, by a browser with nothing on screen; LibreOffice when there's no browser."""
    browser = _browser()
    if not browser:
        if _soffice():
            return _office_pdf(full, out_dir, web=True)
        raise Cant("Can't print web pages here: that needs Chrome, Chromium, Edge or LibreOffice.")
    pdf = os.path.join(out_dir, "page.pdf")
    url = "file:///" + os.path.abspath(full).replace(os.sep, "/").lstrip("/")
    # its own profile: with the browser already open, a headless run on the usual profile
    # hands the page to that window and exits without a PDF
    _run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={os.path.join(out_dir, 'browser')}",
          f"--print-to-pdf={pdf}", url], timeout=CONVERT_SECONDS)
    if not os.path.isfile(pdf):
        raise Cant(f"The browser couldn't turn {os.path.basename(full)} into something printable.")
    return pdf


def _ext(full):
    return os.path.splitext(full)[1].lower() or "(no extension)"


def _is_text(full):
    """The file tools' rule: no NUL byte near the start (tools/files.py _is_text)."""
    try:
        with open(full, "rb") as f:
            return b"\0" not in f.read(8192)
    except OSError:
        return False


def plan(full):
    """How this file reaches the printer: 'direct', 'office', 'web', and on Windows 'draw',
    'notepad' or 'shell'. Raises Cant for a type nothing here prints."""
    ext = _ext(full)
    if ext in WEB:
        return "web"
    if WINDOWS:
        if ext in PDF or ext in IMAGES:
            return "draw"
        if ext in TEXT or (ext not in OFFICE and _is_text(full)):
            return "notepad"
        return "shell"
    if ext in PDF or ext in IMAGES or ext in TEXT:
        return "direct"
    if ext in OFFICE:
        return "office"
    if _is_text(full):
        return "direct"
    raise Cant(f"Can't print {ext} files here: no program on this computer can print them.")


# ---------------------------------------------------------------------------
# Sending it, and reading the queue back
# ---------------------------------------------------------------------------
def _lp(path, printer, title):
    code, out = _run(["lp", "-d", printer, "-t", title, path])
    m = re.search(r"request id is (\S+)", out)
    if code != 0 or not m:
        raise Cant(f"The printer wouldn't take it: {out.strip() or f'lp failed ({code})'}.")
    return m.group(1)


def _cups_state(printer):
    """'' when it's fine (idle or printing), else what's wrong in the printer's own words."""
    _, out = _run(["lpstat", "-p", printer])
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if not lines:
        return ""
    first = lines[0].lower()
    if " disabled" in first or "paused" in first:
        reason = lines[1] if len(lines) > 1 else "it's paused"
        return reason.rstrip(".")
    return ""


def _draw(path, printer, title):
    """PDF pages or an image, drawn straight onto the printer (Windows)."""
    try:
        import win32con
        import win32ui
        from PIL import Image, ImageWin
    except ImportError:
        raise Cant("Printing PDFs and pictures on Windows needs two Python packages: "
                   "pip install pypdfium2 pywin32") from None
    if _ext(path) in PDF:
        try:
            import pypdfium2 as pdfium
        except ImportError:
            raise Cant("Printing PDFs on Windows needs pypdfium2: pip install pypdfium2") from None
        doc = pdfium.PdfDocument(path)
        # one page at a time: at 300 dpi a page is ~25 MB, and a long PDF all at once was gigabytes
        pages = (doc[i].render(scale=300 / 72).to_pil() for i in range(len(doc)))
    else:
        pages = iter([Image.open(path)])
    dc = win32ui.CreateDC()
    dc.CreatePrinterDC(printer)
    width, height = dc.GetDeviceCaps(win32con.HORZRES), dc.GetDeviceCaps(win32con.VERTRES)
    dc.StartDoc(title)
    try:
        for img in pages:
            img = img.convert("RGB")
            scale = min(width / img.width, height / img.height)
            w, h = int(img.width * scale), int(img.height * scale)
            left, top = (width - w) // 2, (height - h) // 2
            dc.StartPage()
            ImageWin.Dib(img).draw(dc.GetHandleOutput(), (left, top, left + w, top + h))
            dc.EndPage()
    finally:
        dc.EndDoc()
        dc.DeleteDC()
    return ""


def _shell_print(path, printer):
    """Hand it to the program that owns the file type (Windows): Word for .docx, and so on."""
    import win32api
    try:
        win32api.ShellExecute(0, "printto", path, f'"{printer}"', ".", 0)
    except Exception:
        try:
            win32api.ShellExecute(0, "print", path, None, ".", 0)
        except Exception:
            raise Cant(f"Can't print {_ext(path)} files here: Windows has no program set up "
                       "to print them.") from None
    return ""


def _windows_state(printer):
    import win32print
    # the PRINTER_STATUS_ flags that stop a job (low toner doesn't, so it isn't here)
    flags = {0x1: "it's paused", 0x2: "it has an error", 0x8: "paper is jammed", 0x10: "it's out of paper",
             0x40: "it has a paper problem", 0x80: "it's offline", 0x40000: "it's out of toner",
             0x100000: "it needs someone to look at it", 0x400000: "a door is open"}
    h = win32print.OpenPrinter(printer)
    try:
        status = win32print.GetPrinter(h, 2)["Status"]
    finally:
        win32print.ClosePrinter(h)
    return ", ".join(words for bit, words in flags.items() if status & bit)


def send(full, printer):
    """Print it. (job id or '', what's wrong with the printer or '')."""
    title = os.path.basename(full)
    how = plan(full)
    with tempfile.TemporaryDirectory(prefix="luna-print-") as tmp:
        path = full
        if how == "office":
            path = _office_pdf(full, tmp)
        elif how == "web":
            path = _page_pdf(full, tmp)
        if WINDOWS:
            if how in ("draw", "web"):
                job = _draw(path, printer, title)
            elif how == "notepad":
                _run(["notepad", "/pt", path, printer], timeout=60)      # prints and closes, nothing on screen
                job = ""
            else:
                job = _shell_print(path, printer)
            return job, _windows_state(printer)
        job = _lp(path, printer, title)
        return job, _cups_state(printer)


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def _ask(full, printer, usual, how):
    """Your own turn: a popup, every time. True on yes."""
    from tools import files

    import ui

    title = f"print {files._display(full)}"
    body = [f"on:      {printer}" + (" (the usual printer)" if printer == usual else ""),
            "what:    the whole document, 1 copy"]
    if how in ("office", "web"):
        body.append("first:   " + ("made into a PDF by LibreOffice" if how == "office" else "made into a PDF"))
    turn = turnctx.current()
    if turn.approver is not None:                         # a phone station asks on its own screen
        return bool(turn.approver("print", title, body, False))
    return bool(ui.ask_approval(title=title, body=body, note="paper and ink: nothing else changes",
                                timeout=config.FILES_APPROVAL_TIMEOUT))


def _print_file(path, printer=""):
    from tools import files

    turn = turnctx.current()
    if turn.remote:
        return ("Printing only works from your own conversation here or a scheduled job, "
                "not from Discord or stream chat.")
    if not files._can_read():
        return "Reading files is off (tools pane, Permissions), so printing is too."
    try:
        full = files.resolve(path)
    except files.Refused as e:
        return f"Refused: {e}"
    if not os.path.isfile(full):
        return f"{files._display(full)} doesn't exist" if not os.path.exists(full) \
            else f"{files._display(full)} isn't a file"
    try:
        how = plan(full)
        chosen, usual = _pick(printer)
    except Cant as e:
        return str(e)
    except Exception as e:
        logbook.warn(NAME, "couldn't list printers: %s", e)
        return f"Couldn't reach the print system: {e}"
    name = os.path.basename(full)
    if turn.job:
        logbook.info(NAME, "job %s: printing %s on %s, not asked (a scheduled job)", turn.job, full, chosen)
    elif not _ask(full, chosen, usual, how):
        return "The user didn't allow that - not printed. Don't retry."
    try:
        job, wrong = send(full, chosen)
    except Cant as e:
        return str(e)
    except Exception as e:
        logbook.warn(NAME, "printing %s failed: %s", full, e)
        return f"Couldn't print {name}: {type(e).__name__}: {e}"
    logbook.info(NAME, "printed %s on %s%s%s", full, chosen, f" (job {job})" if job else "",
                 f": the printer says {wrong}" if wrong else "")
    sent = f"Sent {name} to {chosen}" + (f" (job {job})" if job else "")
    if wrong:
        return f"{sent}, but the printer says: {wrong}. It won't come out until that's fixed."
    return f"{sent}. It's printing."


def _register_tools():
    import tools

    tools.register_external(
        "print_file",
        "Print a whole file on a printer. If you only know the file's name, find it first with "
        "search_files. The user approves each print in a popup: call it once and report what it says.",
        {"path": {"type": "string", "description": "The file's path, under ~."},
         "printer": {"type": "string",
                     "description": "Optional: a printer's name. Leave it empty for the usual printer."}},
        required=("path",), run=_print_file, group="Printer",
        available=running, why=lambda: "printing is off - /printer on",
    )


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def available():
    if WINDOWS:
        try:
            import win32print  # noqa: F401
            return True
        except ImportError:
            return False
    return shutil.which("lp") is not None and shutil.which("lpstat") is not None


def why_unavailable():
    if available():
        return ""
    return ("printing on Windows needs pywin32: pip install pywin32 pypdfium2" if WINDOWS
            else "no print system here: CUPS (lp and lpstat) isn't installed")


def running():
    return _running


def start(model=None):
    global _running
    problem = why_unavailable()
    if problem:
        return False, problem
    _running = True
    try:
        names, usual = printers()
    except Exception as e:
        return True, f"printing is on, but the printers couldn't be listed: {e}"
    if not names:
        return True, "printing is on, but no printers are set up on this computer"
    return True, f"printing is on: {len(names)} printer{'s' if len(names) != 1 else ''}, usual one {usual or names[0]}"


def stop():
    global _running
    _running = False
    return True, "printing is off"


def status():
    lines = [f"printer: {'on' if _running else 'off'}"]
    if not available():
        return "\n".join(lines + [f"  {why_unavailable()}"])
    try:
        names, usual = printers()
    except Exception as e:
        return "\n".join(lines + [f"  couldn't list printers: {e}"])
    setting = settings()["printer"]
    for n in names:
        marks = [m for m, on in (("the usual one", n == usual), ("set in plugins.printer.printer", n == setting)) if on]
        lines.append(f"  {n}" + (f"  ({', '.join(marks)})" if marks else ""))
    return "\n".join(lines if names else lines + ["  no printers are set up on this computer"])


_register_tools()
