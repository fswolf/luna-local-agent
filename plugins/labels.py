"""Label printing - text, a QR code or a barcode, drawn to fit the label.

    /labels on      her print_label tool appears
    /labels off     it goes
    /labels         the label printers set up

She draws the label herself, sized for what's loaded, then sends it one of
three ways, set per printer:

    system    a printer the computer already prints to (CUPS, Windows):
              DYMO LabelWriter, Brother P-touch with Brother's driver, Zebra
              through LPrint, Rollo and other shipping-label printers
    brother   a Brother QL on the network (QL-710W, 720NW, 810W, 820NWB,
              1110NWB...), straight to it on port 9100: no driver. Needs the
              brother_ql_next package
    zpl       a Zebra, or any printer that speaks ZPL (most shipping and
              barcode printers), straight to it on port 9100

    "labels": {
        "enabled": false,
        "printers": {},     # by the name she'll use, see below
        "printer": "",      # which one when none is named; empty: the first
        "font": ""          # a .ttf for the text; empty: a bold system font
    }

printers:
    "dymo":     {"system": "DYMO_LabelWriter_450", "size": "28x89mm"}
    "shipping": {"system": "Rollo", "size": "4x6in"}
    "brother":  {"brother": "192.168.0.50", "model": "QL-820NWB", "label": "62x29"}
    "zebra":    {"zpl": "192.168.0.60", "size": "2x1in", "dpi": 203}

size is across the print head first, then along it; mm or in. (A DYMO's
address labels go in short side first: 28x89mm.) A Brother's
label is its own name for the roll (62, 62x29, 29x90, d24...): /labels lists
them. An endless Brother roll is cut to fit what's printed.

print_label asks first on your own turn, like print_file: a popup with what's
on it. Discord and a station ask their own way; a scheduled job prints
without asking. A picture of the last label is kept in labels/ in her folder.
"""
import functools
import os
import re
import socket
import tempfile

import config
from core import logbook, turnctx

NAME = "labels"
SUMMARY = "print labels: text, QR codes and barcodes, sized for the label (DYMO, Brother QL, Zebra and others)"
TITLE = "Labels"

WINDOWS = os.name == "nt"
KINDS = ("system", "brother", "zpl")
PORT = 9100
TIMEOUT = 10
MAX_COPIES = 50
SYSTEM_DPI = 300
MAX_LINES = 8
MIN_TEXT_MM = 2.0            # the smallest text drawn, top of an accent to the bottom of a g: capitals about 1.4 mm
NARROW = 400                # dots: an endless roll up to this wide (about 34 mm) is tape
FONTS = ("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf",
         "NotoSans-Bold.ttf", "FreeSansBold.ttf", "Helvetica.ttc")
FONT_DIRS = ("/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.local/share/fonts"),
             os.path.expanduser("~/.fonts"), "/Library/Fonts", "/System/Library/Fonts",
             os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"))

_running = False


class Cant(Exception):
    """Why the label can't be made or sent, in words she can pass on."""


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def _size(text):
    """"62x29mm", "4x6in", "2.25 x 1.25 in" -> (across, along) in mm, or None."""
    m = re.fullmatch(r"\s*([\d.]+)\s*[x×]\s*([\d.]+)\s*(mm|in|inch|inches|\")?\s*", str(text or ""), re.I)
    if not m:
        return None
    try:
        a, b = float(m.group(1)), float(m.group(2))
    except ValueError:
        return None
    unit = 25.4 if (m.group(3) or "mm").lower() in ("in", "inch", "inches", '"') else 1.0
    return (a * unit, b * unit) if a > 0 and b > 0 else None


def _entry(name, e):
    """One printers entry, checked: {name, kind, where, size, dpi, model, label}, or (None, why)."""
    if not isinstance(e, dict):
        return None, "should be {\"system\": ...}, {\"brother\": ...} or {\"zpl\": ...}"
    kinds = [k for k in KINDS if str(e.get(k) or "").strip()]
    if len(kinds) != 1:
        return None, "needs exactly one of system, brother or zpl"
    kind = kinds[0]
    p = {"name": str(name).strip(), "kind": kind, "where": str(e[kind]).strip(),
         "size": _size(e.get("size")), "model": str(e.get("model") or "").strip(),
         "label": str(e.get("label") or "").strip()}
    try:
        p["dpi"] = int(e.get("dpi") or (203 if kind == "zpl" else SYSTEM_DPI))
    except (TypeError, ValueError):
        return None, "dpi should be a number, like 203 or 300"
    if kind == "brother":
        if not p["model"] or not p["label"]:
            return None, "a Brother needs its model (QL-820NWB) and label (62, 62x29...)"
    elif not p["size"]:
        return None, "needs its label size, like \"62x29mm\" or \"4x6in\""
    return p, ""


def settings():
    s = config.plugin_settings(NAME)
    raw = s.get("printers") or {}
    printers, problems = [], []
    for name, e in (raw.items() if isinstance(raw, dict) else []):
        p, why = _entry(name, e)
        if p:
            printers.append(p)
        else:
            problems.append(f"{name}: {why}")
    return {"printers": printers, "problems": problems, "printer": str(s.get("printer") or "").strip(),
            "font": str(s.get("font") or "").strip()}


def _pick(asked):
    s = settings()
    if not s["printers"]:
        raise Cant("No label printer is set up (plugins.labels.printers)."
                   + (f" Not read: {'; '.join(s['problems'])}." if s["problems"] else ""))
    want = str(asked or "").strip().lower() or s["printer"].lower()
    if not want:
        return s["printers"][0]
    exact = [p for p in s["printers"] if p["name"].lower() == want]
    part = [p for p in s["printers"] if want in p["name"].lower()]
    if exact or len(part) == 1:
        return (exact or part)[0]
    names = ", ".join(p["name"] for p in s["printers"])
    if part:
        raise Cant(f'"{asked or want}" could be more than one label printer: {", ".join(p["name"] for p in part)}.')
    raise Cant(f'No label printer called "{asked or want}". Label printers: {names}.')


# ---------------------------------------------------------------------------
# Barcodes: Code 128, drawn as bars
# ---------------------------------------------------------------------------
# Each value's bar and space widths, bar first (106 is the stop).
_C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 "
         "122132 122231 113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 "
         "321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 112313 132113 132311 "
         "211313 231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 "
         "213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 111422 "
         "121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 "
         "241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 "
         "412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 "
         "211214 211232 2331112").split()
START_B, START_C, STOP = 104, 105, 106


def code128(text):
    """The widths of its bars and spaces, quiet zones not included. Numbers with an even
    count of digits use the denser digit pairs (code C)."""
    text = str(text)
    if not text or any(not 32 <= ord(c) <= 126 for c in text):
        raise Cant("A barcode takes plain letters, digits and symbols (no accents or emoji).")
    if text.isdigit() and len(text) % 2 == 0 and len(text) >= 4:
        values = [START_C] + [int(text[i:i + 2]) for i in range(0, len(text), 2)]
    else:
        values = [START_B] + [ord(c) - 32 for c in text]
    check = (values[0] + sum(i * v for i, v in enumerate(values[1:], 1))) % 103
    return [int(w) for v in values + [check, STOP] for w in _C128[v]]


# ---------------------------------------------------------------------------
# Drawing the label
# ---------------------------------------------------------------------------
def _font_path():
    return _find_font(settings()["font"])


@functools.lru_cache(maxsize=4)
def _find_font(wanted):
    """The .ttf to draw with: the setting's, else the first bold system font. Looked for once."""
    if wanted:
        path = os.path.expanduser(wanted)
        if os.path.isfile(path):
            return path
        logbook.warn(NAME, "plugins.labels.font: %s isn't there, using a system font", wanted)
    found = {}
    for folder in FONT_DIRS:
        if os.path.isdir(folder):
            for root, _dirs, names in os.walk(folder):
                for name in set(names) & set(FONTS):
                    found.setdefault(name, os.path.join(root, name))
    return next((found[want] for want in FONTS if want in found), "")    # in the order they're liked


def _font(size, path=None):
    from PIL import ImageFont

    path = _font_path() if path is None else path
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def _fit(lines, width, height, least):
    """The biggest font the lines fit in (width, height) at, and that size. None if they'd need
    smaller than least pixels: text that small prints as a smudge."""
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("1", (1, 1)))
    path = _font_path()
    best = None
    lo, hi = least, max(least, height)
    while lo <= hi:
        mid = (lo + hi) // 2
        font = _font(mid, path)
        w = max(probe.textbbox((0, 0), ln or " ", font=font, anchor="la")[2] for ln in lines)
        if w <= width and _block(font, len(lines))[0] <= height:
            best, lo = (font, mid), mid + 1
        else:
            hi = mid - 1
    return best


def _block(font, n):
    """(height of n lines, one line's step): a line is the font's ascent to its descent, so
    accents and descenders stay inside it."""
    ascent, descent = font.getmetrics()
    line = ascent + descent
    step = line + max(1, line // 8)
    return step * (n - 1) + line, step


def _qr(data, side):
    """The QR code as a 1-bit image no bigger than side, in whole pixels per module (a scaled
    QR blurs on a thermal head). None if it can't fit legibly."""
    try:
        import segno
    except ImportError:
        raise Cant("QR codes need the segno package: pip install segno") from None
    from PIL import Image

    code = segno.make(str(data), error="m", micro=False)
    rows = [list(r) for r in code.matrix_iter(scale=1, border=2)]
    scale = side // len(rows)
    if scale < 2:
        return None
    img = Image.new("1", (len(rows) * scale,) * 2, 1)
    px = img.load()
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            if dark:
                for dy in range(scale):
                    for dx in range(scale):
                        px[x * scale + dx, y * scale + dy] = 0
    return img


def _barcode(data, width, height):
    """Code 128 in whole pixels per bar, with its quiet zones, centred in width. None if it
    won't fit at 2 pixels a bar or more."""
    from PIL import Image, ImageDraw

    widths = code128(data)
    modules = sum(widths) + 20                          # 10 modules of quiet space each side
    scale = width // modules
    if scale < 2:
        return None
    img = Image.new("1", (width, height), 1)
    draw = ImageDraw.Draw(img)
    x = (width - sum(widths) * scale) // 2
    for i, w in enumerate(widths):
        if i % 2 == 0:
            draw.rectangle([x, 0, x + w * scale - 1, height - 1], fill=0)
        x += w * scale
    return img


def render(text="", qr="", barcode="", width=0, height=0, roll=0, least=0, dpi=300):
    """The label as a 1-bit image, width across the print head and height along it. roll > 0
    is an endless roll that wide: the length is chosen to fit, least at the shortest (width and
    height ignored). dpi sets the smallest text worth drawing.

    Laid out landscape whichever way the label runs: a barcode along the bottom at full width,
    above it a QR code on the left and the text beside it."""
    from PIL import Image, ImageDraw

    lines = [ln.strip() for ln in str(text or "").strip().splitlines() if ln.strip()]
    if len(lines) > MAX_LINES:
        raise Cant(f"A label takes {MAX_LINES} lines at most; that's {len(lines)}. Shorten it, or split it over two labels.")
    if not lines and not qr and not barcode:
        raise Cant("Nothing to print: give it some text, a QR code or a barcode.")
    short = roll if roll else min(width, height)
    smallest = _dots(MIN_TEXT_MM, dpi)
    margin = max(4, short // 20)
    inner = short - 2 * margin
    bar_h = (inner * 2 // 5 if (lines or qr) else inner) if barcode else 0
    top_h = inner - (bar_h + margin if barcode else 0) if (lines or qr) else 0
    qr_img = None
    if qr:
        qr_img = _qr(qr, top_h)
        if qr_img is None:
            raise Cant("That QR code holds too much for this label: shorten it, or use a bigger label.")
    if roll:                                             # as long as it needs
        fitted = _fit(lines, 10 ** 6, top_h, smallest) if lines else None
        probe = ImageDraw.Draw(Image.new("1", (1, 1)))
        text_w = max(probe.textbbox((0, 0), ln, font=fitted[0], anchor="la")[2] for ln in lines) if fitted else 0
        top_w = (qr_img.width if qr_img else 0) + (margin if qr_img and lines else 0) + text_w
        bar_w = (sum(code128(barcode)) + 20) * 3 if barcode else 0
        long = max(2 * margin + max(top_w, bar_w), short * 3 // 2, least)
        width, height = short, long
    W, H = max(width, height), min(width, height)        # landscape while drawing
    label = Image.new("1", (W, H), 1)
    if barcode:
        bar = _barcode(barcode, W, bar_h)               # the blank margins count as its quiet zones
        if bar is None:
            raise Cant("That barcode is too long for this label: shorten it, or use a QR code.")
        label.paste(bar, (0, H - margin - bar_h))
    x = margin
    if qr_img:
        label.paste(qr_img, (x, margin + (top_h - qr_img.height) // 2))
        x += qr_img.width + margin
    if lines:
        room_w = W - margin - x
        fitted = _fit(lines, room_w, top_h, smallest) if room_w > 0 else None
        if not fitted:
            raise Cant("That much text won't fit on this label legibly: shorten it"
                       + (", or print the QR code on its own." if qr_img else "."))
        font = fitted[0]
        total, step = _block(font, len(lines))
        y = margin + (top_h - total) // 2
        draw = ImageDraw.Draw(label)
        for ln in lines:
            box = draw.textbbox((0, 0), ln, font=font, anchor="la")
            draw.text((x + (room_w - (box[2] - box[0])) // 2 - box[0], y), ln, font=font, fill=0, anchor="la")
            y += step
    if width < height:                                   # the label runs along the head: turn it to fit
        label = label.rotate(90, expand=True)
    return label


def _dots(mm, dpi):
    return max(1, round(mm / 25.4 * dpi))


# ---------------------------------------------------------------------------
# Sending it
# ---------------------------------------------------------------------------
def _host_port(where):
    if where.startswith("[") and "]:" in where:                     # [fe80::1]:9100
        host, _, port = where[1:].partition("]:")
        where = host
    else:
        host, _, port = where.rpartition(":") if where.count(":") == 1 else (where, "", "")
    try:
        return (host or where).strip("[] "), int(port) if port else PORT
    except ValueError:
        raise Cant(f"{where!r} isn't an address (host, or host:port)") from None


def _raw(where, data):
    host, port = _host_port(where)
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT) as s:
            s.settimeout(TIMEOUT)
            s.sendall(data)
    except OSError as e:
        raise Cant(f"the printer at {host}:{port} didn't take it ({e.strerror or e})") from None


def zpl(image, copies):
    """The label as ZPL: one graphic field, whole bytes a row."""
    from PIL import ImageOps

    W, H = image.size
    row = (W + 7) // 8
    data = ImageOps.invert(image.convert("L")).convert("1").tobytes()   # ZPL: 1 is black, and the row's spare bits white
    hexed = data.hex().upper()
    return (f"^XA^PW{W}^LL{H}^LH0,0^FO0,0^GFA,{len(data)},{len(data)},{row},{hexed}^FS"
            f"^PQ{copies},0,1,Y^XZ").encode("ascii")


def _brother_label(p):
    try:
        from brother_ql.labels import ALL_LABELS
        from brother_ql.models import ALL_MODELS
    except ImportError:
        raise Cant("A Brother QL on the network needs the brother_ql_next package: pip install brother_ql_next") from None
    model = next((m for m in ALL_MODELS if m.identifier == p["model"]), None)
    if model is None:
        raise Cant(f"{p['model']} isn't a Brother QL model brother_ql knows (the QL-500 to QL-1115NWB).")
    label = next((lb for lb in ALL_LABELS if lb.identifier == p["label"]), None)
    if label is None:
        raise Cant(f"{p['label']} isn't a Brother label name: /labels lists them.")
    if label.restricted_to_models and p["model"] not in label.restricted_to_models:
        raise Cant(f"The {p['label']} label doesn't fit a {p['model']}.")
    return label, model.min_max_length_dots[0]           # the shortest it feeds


def draw_for(p, text, qr, barcode):
    """The label for this printer, at its resolution and size."""
    if p["kind"] == "brother":
        label, least = _brother_label(p)
        across, along = label.dots_printable
        if along:
            return render(text, qr, barcode, across, along)
        if across <= NARROW:                             # tape: text as tall as the tape, as long as it needs
            return render(text, qr, barcode, roll=across, least=least)
        last = None
        for along in (across // 2, across * 3 // 4, across):   # a wide roll: cut like a label, longer only if needed
            try:
                return render(text, qr, barcode, across, max(along, least))
            except Cant as e:
                last = e
        raise last
    across, along = (_dots(mm, p["dpi"]) for mm in p["size"])
    return render(text, qr, barcode, across, along, dpi=p["dpi"])


def _brother_send(p, image, copies):
    from brother_ql.conversion import convert
    from brother_ql.raster import BrotherQLRaster

    qlr = BrotherQLRaster(p["model"])
    try:
        convert(qlr, [image.convert("RGB")] * copies, p["label"], rotate="0", cut=True, dither=False,
                compress=True, red=p["label"].endswith("red"), threshold=50)
    except Exception as e:
        raise Cant(f"brother_ql couldn't make the label: {e}") from None
    _raw(p["where"], qlr.data)


def _system_send(p, image, copies):
    from plugins import printer as office

    names, _usual = office.printers()
    match = [n for n in names if n.lower() == p["where"].lower()]
    if not match:
        raise Cant(f'The computer has no printer called "{p["where"]}". Printers here: {", ".join(names) or "none"}.')
    name = match[0]
    with tempfile.TemporaryDirectory(prefix="luna-label-") as tmp:
        path = os.path.join(tmp, "label.png")
        image.save(path, dpi=(p["dpi"], p["dpi"]))
        if WINDOWS:
            for _ in range(copies):
                office._draw(path, name, "label")
            return ""
        pdf = os.path.join(tmp, "label.pdf")
        image.convert("L").save(pdf, resolution=p["dpi"])            # a page the label's own size
        w, h = (round(mm) for mm in p["size"])
        code, out = office._run(["lp", "-d", name, "-t", "label", "-n", str(copies),
                                 "-o", f"media=Custom.{w}x{h}mm", "-o", "fit-to-page", pdf])
        m = re.search(r"request id is (\S+)", out)
        if code != 0 or not m:
            raise Cant(f"The printer wouldn't take it: {out.strip() or f'lp failed ({code})'}.")
        return m.group(1)


def send(p, image, copies):
    if p["kind"] == "brother":
        _brother_send(p, image, copies)
        return ""
    if p["kind"] == "zpl":
        _raw(p["where"], zpl(image, copies))
        return ""
    return _system_send(p, image, copies)


def _keep(image):
    folder = os.path.join(config.AGENT_DIR, "labels")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "last.png")
    image.save(path)
    return path


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def _ask(p, text, qr, barcode, copies):
    import ui

    body = [f"on:      {p['name']}"]
    for ln in str(text or "").strip().splitlines()[:8]:
        if ln.strip():
            body.append(f"text:    {ln.strip()[:60]}")
    if qr:
        body.append(f"QR code: {str(qr)[:60]}")
    if barcode:
        body.append(f"barcode: {str(barcode)[:60]}")
    body.append(f"copies:  {copies}")
    title = "print a label" if copies == 1 else f"print {copies} labels"
    turn = turnctx.current()
    if turn.approver is not None:
        return bool(turn.approver("print", title, body, False))
    return bool(ui.ask_approval(title=title, body=body, note="labels: nothing else changes",
                                timeout=config.FILES_APPROVAL_TIMEOUT))


def print_label(text="", qr="", barcode="", copies=1, printer=""):
    try:
        copies = 1 if copies in (None, "") else int(copies)
    except (TypeError, ValueError):
        return f"Copies must be a number, 1 to {MAX_COPIES}."
    if not 1 <= copies <= MAX_COPIES:
        return f"Copies must be 1 to {MAX_COPIES}."
    try:
        p = _pick(printer)
        image = draw_for(p, text, qr, barcode)
    except Cant as e:
        return str(e)
    except ImportError:
        return "Drawing labels needs the pillow package: pip install pillow"
    try:
        picture = _keep(image)
    except OSError:
        picture = ""
    turn = turnctx.current()
    if turn.job:
        logbook.info(NAME, "job %s: %d label(s) on %s, not asked (a scheduled job)", turn.job, copies, p["name"])
    elif not _ask(p, text, qr, barcode, copies):
        return "The user didn't allow that - not printed. Don't retry."
    try:
        job = send(p, image, copies)
    except Cant as e:
        return f"Couldn't print the label: {e}"
    except Exception as e:
        logbook.warn(NAME, "printing a label on %s failed: %s", p["name"], e)
        return f"Couldn't print the label: {type(e).__name__}: {e}"
    logbook.info(NAME, "%d label(s) on %s%s", copies, p["name"], f" (job {job})" if job else "")
    what = "a label" if copies == 1 else f"{copies} labels"
    return f"Sent {what} to {p['name']}." + (f" A picture of it: {picture}" if picture else "")


def _register_tools():
    import tools

    tools.register_external(
        "print_label",
        "Print a label: a few lines of text, a QR code, a barcode, or a mix, drawn to fit the label "
        "printer's label. The user approves it in a popup: call it once and report what it says.",
        {"text": {"type": "string", "description": "The words, one line per line (8 at most). Short fits bigger."},
         "qr": {"type": "string", "description": "Optional: what the QR code holds (a link, an ID, any text)."},
         "barcode": {"type": "string", "description": "Optional: what the barcode holds (Code 128: letters and digits)."},
         "copies": {"type": "integer", "description": "How many. 1 unless they said."},
         "printer": {"type": "string", "description": "Optional: which label printer. Leave empty for the usual one."}},
        run=print_label, group="Labels",
        available=running, why=lambda: "label printing is off - /labels on",
    )


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def _has_pillow():
    import importlib.util
    return importlib.util.find_spec("PIL") is not None


def available():
    return True


def why_unavailable():
    if not _has_pillow():
        return "drawing labels needs the pillow package: pip install pillow"
    s = settings()
    if not s["printers"]:
        return ("no label printer set up (plugins.labels.printers)"
                + (f": {'; '.join(s['problems'])}" if s["problems"] else ""))
    return ""


def running():
    return _running


def start(model=None):
    global _running
    problem = why_unavailable()
    if problem:
        return False, problem
    _running = True
    s = settings()
    extra = f" (not read: {'; '.join(s['problems'])})" if s["problems"] else ""
    return True, f"label printing is on: {', '.join(p['name'] for p in s['printers'])}{extra}"


def stop():
    global _running
    _running = False
    return True, "label printing is off"


def status():
    s = settings()
    lines = [f"labels: {'on' if _running else 'off'}"]
    for p in s["printers"]:
        size = p["label"] if p["kind"] == "brother" else "x".join(f"{mm:g}" for mm in p["size"]) + "mm"
        lines.append(f"  {p['name']}: {p['kind']} {p['where']}, {size}"
                     + (f", {p['model']}" if p["model"] else ""))
    lines += [f"  not read - {why}" for why in s["problems"]]
    try:
        from brother_ql.labels import ALL_LABELS
        lines.append("  Brother label names: " + ", ".join(lb.identifier for lb in ALL_LABELS))
    except ImportError:
        pass
    if len(lines) == 1:
        lines.append("  none set up (plugins.labels.printers)")
    return "\n".join(lines)


_register_tools()
