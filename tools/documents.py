"""Office documents: reading them (read_file hands them here) and writing
them (write_document).

Reading turns .docx .odt .xlsx .ods .pptx .odp .pdf into text the model
can use: headings as #, lists as -, tables and sheets as | rows |, slides
with their speaker notes. Spreadsheets show cell values with the formula
beside them. The OOXML and ODF formats are zip files of XML, read here
with the standard library; PDF needs pypdf or pdftotext; the old binary
formats (.doc .xls .ppt .rtf) are converted with LibreOffice first.

Writing builds .docx .odt .xlsx .ods .csv from scratch with the standard
library, and .pdf by converting a .odt or .xlsx with LibreOffice. Two
inputs:

  content   text with a small markdown subset: # headings (1-3), - and
            1. lists, | tables |, **bold** and *italic*. For documents.
  rows      a list of rows, or {"Sheet name": rows, ...} for several
            sheets. Numbers stay numbers, text starting with = is a
            formula (Excel syntax, converted for .ods). For spreadsheets.

Or a template: a .docx .odt .xlsx .ods with {{field}} placeholders, from
files.office_folder/templates or any path, filled from `fields`. The
result lists placeholders left unfilled, so missing data is reported
instead of invented. A template with no fields given returns its
placeholder names and writes nothing.

Writes go through the same approval as write_file (tools/files.py _ask).
"""
import csv
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

import config
from core import logbook

from . import files
from . import tool

READS = (".docx", ".docm", ".odt", ".xlsx", ".xlsm", ".ods", ".pptx", ".odp", ".pdf",
         ".doc", ".xls", ".ppt", ".rtf")
WRITES = (".docx", ".odt", ".xlsx", ".ods", ".csv", ".pdf")
SHEETS = (".xlsx", ".ods", ".csv")
MAX_FILE = 25 * 1024 * 1024       # an office file to read
MAX_MEMBER = 60 * 1024 * 1024     # one XML part inside it, uncompressed (a zip bomb stops here)
MAX_ROWS = 200                    # a sheet's rows shown when no range is asked for
MAX_COLS = 40                     # ...and its columns, whatever the range
MAX_PDF_CHARS = 20000             # a whole PDF's text stops about here, with the page to go on from
MAX_CELLS = 200000                # cells read from one sheet

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
OFF = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
TBL = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
DRW = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
PRS = "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"


class Failed(Exception):
    """A document that can't be read or written; the message goes to the model."""


def _q(ns, tag):
    return f"{{{ns}}}{tag}"


# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------
def _part(z, name):
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_MEMBER:
        raise Failed(f"{name} inside the file is {info.file_size // 1048576} MB unpacked - too big")
    return z.read(name)


def _xml(z, name):
    data = _part(z, name)
    return ET.fromstring(data) if data is not None else None


def _rels(z, name):
    """{id: target path inside the zip} for a part's relationships."""
    folder, base = os.path.split(name)
    root = _xml(z, f"{folder}/_rels/{base}.rels" if folder else f"_rels/{base}.rels")
    out = {}
    for rel in (root if root is not None else []):
        target = rel.get("Target", "")
        if rel.get("TargetMode") == "External":
            continue
        path = target.lstrip("/") if target.startswith("/") else os.path.normpath(os.path.join(folder, target))
        out[rel.get("Id")] = (path.replace(os.sep, "/"), rel.get("Type", ""))
    return out


def soffice():
    """LibreOffice's command, or None."""
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    for path in ("/Applications/LibreOffice.app/Contents/MacOS/soffice",
                 r"C:\Program Files\LibreOffice\program\soffice.exe",
                 r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
        if os.path.isfile(path):
            return path
    return None


def _convert(src, kind, outdir):
    """src converted by LibreOffice to `kind` (pdf, docx...) in outdir: the new path."""
    office = soffice()
    if not office:
        raise Failed(f"converting to .{kind} needs LibreOffice (soffice), which isn't installed")
    # its own profile, so a LibreOffice already open on the desktop doesn't block it
    profile = "file://" + os.path.join(outdir, "profile").replace(os.sep, "/")
    if not profile.startswith("file:///"):
        profile = "file:///" + profile[7:]
    try:
        done = subprocess.run([office, f"-env:UserInstallation={profile}", "--headless",
                               "--convert-to", kind, "--outdir", outdir, src],
                              capture_output=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise Failed("LibreOffice took over 3 minutes converting it")
    out = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + "." + kind)
    if not os.path.isfile(out):
        detail = (done.stderr or done.stdout or b"").decode("utf-8", "replace").strip()[:200]
        raise Failed(f"LibreOffice couldn't convert it to .{kind}" + (f": {detail}" if detail else ""))
    return out


def _md_table(rows):
    rows = [[" ".join(str(c).split()).replace("|", "/") for c in r] for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Cell references
# ---------------------------------------------------------------------------
def col_index(letters):
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n


def col_letters(n):
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


_REF = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d+)$")


def _split_part(part):
    """'Sheet 2!A1:F40' -> ('Sheet 2', (1, 1, 6, 40)); 'A1:F40' -> ('', box); 'Sheet 2' -> ('Sheet 2', None)."""
    part = str(part or "").strip()
    sheet, _, cells = part.rpartition("!") if "!" in part else ("", "", part)
    sheet = sheet.strip().strip("'")
    a, _, b = cells.partition(":")
    ra, rb = _REF.match(a.strip()), _REF.match((b or a).strip())
    if ra and rb:
        c1, r1, c2, r2 = col_index(ra[1]), int(ra[2]), col_index(rb[1]), int(rb[2])
        return sheet, (min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2))
    return (sheet or cells), None


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def _w_text(p):
    out = []
    for el in p.iter():
        if el.tag == _q(W, "t"):
            out.append(el.text or "")
        elif el.tag == _q(W, "tab"):
            out.append("\t")
        elif el.tag in (_q(W, "br"), _q(W, "cr")):
            out.append("\n")
    return "".join(out)


def _docx_levels(z):
    """{style id: heading level} from styles.xml: by the style's name (heading 1,
    Title) or its outline level, whatever the id is in the editor's language."""
    root = _xml(z, "word/styles.xml")
    out = {}
    for st in (root.iter(_q(W, "style")) if root is not None else []):
        sid = st.get(_q(W, "styleId"), "")
        name = st.find(_q(W, "name"))
        name = (name.get(_q(W, "val"), "") if name is not None else "").lower()
        lvl = st.find(f"{_q(W, 'pPr')}/{_q(W, 'outlineLvl')}")
        m = re.fullmatch(r"heading\s*(\d)", name)
        if m:
            out[sid] = int(m[1])
        elif name == "title":
            out[sid] = 1
        elif lvl is not None and (lvl.get(_q(W, "val")) or "9").isdigit() and int(lvl.get(_q(W, "val"))) < 9:
            out[sid] = int(lvl.get(_q(W, "val"))) + 1
    return out


def _read_docx(z):
    body = _xml(z, "word/document.xml")
    if body is None:
        raise Failed("no word/document.xml - not a Word document")
    levels = _docx_levels(z)
    out = []
    for el in body.iter(_q(W, "body")):
        for child in el:
            if child.tag == _q(W, "p"):
                text = _w_text(child).strip()
                if not text:
                    continue
                style = child.find(f"{_q(W, 'pPr')}/{_q(W, 'pStyle')}")
                name = (style.get(_q(W, "val")) if style is not None else "") or ""
                outline = child.find(f"{_q(W, 'pPr')}/{_q(W, 'outlineLvl')}")
                m = re.search(r"(?i)heading\s*(\d)", name)
                level = (levels.get(name) or (int(m[1]) if m else 0)
                         or (int(outline.get(_q(W, "val"), "9")) + 1 if outline is not None
                             and (outline.get(_q(W, "val")) or "9").isdigit() and int(outline.get(_q(W, "val"))) < 9 else 0))
                if level:
                    out.append("#" * level + " " + text)
                elif child.find(f"{_q(W, 'pPr')}/{_q(W, 'numPr')}") is not None or "list" in name.lower():
                    out.append("- " + text)
                else:
                    out.append(text)
            elif child.tag == _q(W, "tbl"):
                rows = [[" ".join(_w_text(p).strip() for p in tc.iter(_q(W, "p"))).strip()
                         for tc in tr.findall(_q(W, "tc"))] for tr in child.findall(_q(W, "tr"))]
                out.append(_md_table(rows))
    return "\n\n".join(x for x in out if x)


def _odf_text(el):
    """An ODF element's text, with tabs, line breaks and runs of spaces as they show."""
    out = [el.text or ""]
    for child in el:
        tag = child.tag
        if tag == _q(TXT, "s"):
            out.append(" " * int(child.get(_q(TXT, "c"), "1") or 1))
        elif tag == _q(TXT, "tab"):
            out.append("\t")
        elif tag == _q(TXT, "line-break"):
            out.append("\n")
        elif tag not in (_q(OFF, "annotation"), _q(TXT, "note")):
            out.append(_odf_text(child))
        out.append(child.tail or "")
    return "".join(out)


def _odf_blocks(el, out, depth=0):
    for child in el:
        tag = child.tag
        if tag == _q(TXT, "h"):
            text = _odf_text(child).strip()
            if text:
                out.append("#" * min(6, int(child.get(_q(TXT, "outline-level"), "1") or 1)) + " " + text)
        elif tag == _q(TXT, "p"):
            text = _odf_text(child).strip()
            if text:
                out.append(text)
        elif tag == _q(TXT, "list"):
            for item in child.findall(_q(TXT, "list-item")):
                sub = []
                _odf_blocks(item, sub, depth + 1)
                out.extend(("  " * depth + "- " + s) if i == 0 else ("  " * depth + "  " + s)
                           for i, s in enumerate(sub))
        elif tag == _q(TBL, "table"):
            rows = []
            for tr in child.iter(_q(TBL, "table-row")):
                rows.append([" ".join(_odf_text(p).strip() for p in tc.iter(_q(TXT, "p"))).strip()
                             for tc in tr if tc.tag == _q(TBL, "table-cell")])
            out.append(_md_table(rows))
        elif tag in (_q(TXT, "section"), _q(OFF, "text")):
            _odf_blocks(child, out, depth)


def _read_odt(z):
    root = _xml(z, "content.xml")
    if root is None:
        raise Failed("no content.xml - not an OpenDocument file")
    out = []
    for text in root.iter(_q(OFF, "text")):
        _odf_blocks(text, out)
    return "\n\n".join(x for x in out if x)


def _number(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    return str(int(f)) if f.is_integer() and abs(f) < 1e15 else repr(f)


def _xlsx_sheets(z):
    """[(name, path)] in workbook order."""
    book = _xml(z, "xl/workbook.xml")
    if book is None:
        raise Failed("no xl/workbook.xml - not an Excel workbook")
    rels = _rels(z, "xl/workbook.xml")
    out = []
    for sh in book.iter(_q(S, "sheet")):
        rid = sh.get(_q(R, "id"))
        if rid in rels:
            out.append((sh.get("name", ""), rels[rid][0]))
    return out


_DATE_FORMATS = set(range(14, 23)) | {45, 46, 47}     # Excel's built-in date and time formats


def _xlsx_dates(z):
    """(style indexes whose numbers are dates or times, the 1904 date system?)."""
    styles, book = _xml(z, "xl/styles.xml"), _xml(z, "xl/workbook.xml")
    pr = book.find(_q(S, "workbookPr")) if book is not None else None
    in1904 = pr is not None and pr.get("date1904") in ("1", "true")
    if styles is None:
        return set(), in1904
    custom = {nf.get("numFmtId"): nf.get("formatCode", "") for nf in styles.iter(_q(S, "numFmt"))}
    xfs = styles.find(_q(S, "cellXfs"))
    out = set()
    for i, xf in enumerate(xfs if xfs is not None else []):
        fid = xf.get("numFmtId", "0")
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", custom.get(fid, "")).lower()   # quoted text, [colours], \escapes
        if (fid.isdigit() and int(fid) in _DATE_FORMATS) or re.search(r"[dyhs]", code):
            out.add(str(i))
    return out, in1904


def _serial_date(value, in1904):
    """An Excel date number as 2026-12-08, or 2026-12-08 14:30 with a time, or 14:30 for a time alone."""
    import datetime

    try:
        n = float(value)
        when = datetime.datetime(1904, 1, 1) if in1904 else datetime.datetime(1899, 12, 30)
        when += datetime.timedelta(days=n)
    except (TypeError, ValueError, OverflowError):
        return value
    if 0 <= n < 1:
        return when.strftime("%H:%M")
    return when.strftime("%Y-%m-%d" if n == int(n) else "%Y-%m-%d %H:%M")


def _xlsx_cells(z, path):
    """{(col, row): shown text} for one sheet, values with their formula beside them."""
    dates, in1904 = _xlsx_dates(z)
    shared = []
    sst = _xml(z, "xl/sharedStrings.xml")
    if sst is not None:
        for si in sst.findall(_q(S, "si")):
            shared.append("".join(t.text or "" for t in si.iter(_q(S, "t"))))
    sheet = _xml(z, path)
    cells = {}
    if sheet is None:
        return cells
    for c in sheet.iter(_q(S, "c")):
        m = _REF.match(c.get("r", ""))
        if not m:
            continue
        kind, v, f = c.get("t", ""), c.find(_q(S, "v")), c.find(_q(S, "f"))
        value = v.text if v is not None else ""
        if kind == "s":
            try:
                value = shared[int(value)]
            except (ValueError, IndexError):
                value = ""
        elif kind == "inlineStr":
            value = "".join(t.text or "" for t in c.iter(_q(S, "t")))
        elif kind == "b":
            value = "TRUE" if value == "1" else "FALSE"
        elif kind not in ("str", "e", "d"):
            value = _serial_date(value, in1904) if c.get("s") in dates and value else _number(value)
        if f is not None and f.text:
            value = f"{value} (={f.text})"
        if value != "":
            cells[(col_index(m[1]), int(m[2]))] = value
            if len(cells) >= MAX_CELLS:
                break
    return cells


_OF_REF = re.compile(r"\[\$?(?:'((?:[^']|'')+)'|([^.\]'\[]*))\.(\$?[A-Za-z]{1,3}\$?\d+)"
                     r"(?::\$?(?:'(?:[^']|'')+'|[^.\]'\[]*)\.(\$?[A-Za-z]{1,3}\$?\d+))?\]")


def _excel(formula):
    """ODF's of:=SUM([.A1:.B2]; [Sheet2.C3]) as =SUM(A1:B2, Sheet2!C3), the way it's written to us."""
    formula = formula.split(":", 1)[1] if re.match(r"^[a-z]+:=", formula) else formula
    out = []
    for n, piece in enumerate(re.split(r'("[^"]*")', formula)):
        if n % 2 == 0:
            def ref(m):
                sheet = (m[1] or "").replace("''", "'") or m[2] or ""
                sheet = (f"'{sheet}'!" if not re.fullmatch(r"\w+", sheet) else f"{sheet}!") if sheet else ""
                return sheet + m[3] + (f":{m[4]}" if m[4] else "")
            piece = _OF_REF.sub(ref, piece).replace(";", ",")
        out.append(piece)
    return "".join(out)


def _ods_sheets(z):
    """[(name, {(col, row): text})] from content.xml."""
    root = _xml(z, "content.xml")
    if root is None:
        raise Failed("no content.xml - not an OpenDocument file")
    out = []
    for table in root.iter(_q(TBL, "table")):
        cells, row = {}, 0
        for tr in table.iter(_q(TBL, "table-row")):
            reps = min(int(tr.get(_q(TBL, "number-rows-repeated"), "1") or 1), 100000)
            filled, col, line = False, 0, {}
            for tc in tr:
                if tc.tag not in (_q(TBL, "table-cell"), _q(TBL, "covered-table-cell")):
                    continue
                n = min(int(tc.get(_q(TBL, "number-columns-repeated"), "1") or 1), 16384)
                kind = tc.get(_q(OFF, "value-type"), "")
                if kind in ("float", "percentage", "currency"):
                    value = _number(tc.get(_q(OFF, "value")))
                elif kind == "date":
                    value = tc.get(_q(OFF, "date-value"), "")
                elif kind == "boolean":
                    value = "TRUE" if tc.get(_q(OFF, "boolean-value")) == "true" else "FALSE"
                else:
                    value = "\n".join(_odf_text(p) for p in tc.findall(_q(TXT, "p")))
                formula = tc.get(_q(TBL, "formula"), "")
                if formula:
                    shown = _excel(formula)
                    value = f"{value} ({shown})".strip()
                if value:
                    filled = True
                    for k in range(min(n, 64)):
                        line[col + k + 1] = value
                col += n
            if filled:
                for k in range(min(reps, 64)):
                    for c, v in line.items():
                        cells[(c, row + k + 1)] = v
            row += reps
            if len(cells) >= MAX_CELLS:
                break
        out.append((table.get(_q(TBL, "name"), f"Sheet{len(out) + 1}"), cells))
    return out


def _show_sheet(name, cells, box):
    if not cells:
        return f"## {name}\n(empty)"
    cols = [c for c, _ in cells]
    rows = [r for _, r in cells]
    c1, r1, c2, r2 = box or (min(cols), min(rows), max(cols), max(rows))
    last = r2 if box else min(r2, r1 + MAX_ROWS - 1)
    right = min(c2, c1 + MAX_COLS - 1)
    more = ([f"{r2 - last} more rows"] if last < r2 else []) + ([f"columns to {col_letters(c2)}"] if right < c2 else [])
    lines = [f"## {name} ({col_letters(c1)}{r1}:{col_letters(right)}{last}"
             + (f"; {' and '.join(more)} not shown: ask for a range" if more else "") + ")"]
    c2 = right
    lines.append("| row | " + " | ".join(col_letters(c) for c in range(c1, c2 + 1)) + " |")
    for r in range(r1, last + 1):
        line = [str(cells.get((c, r), "")) for c in range(c1, c2 + 1)]
        if any(line):
            lines.append(f"| {r} | " + " | ".join(" ".join(x.split()).replace("|", "/") for x in line) + " |")
    return "\n".join(lines)


def _read_book(sheets, part):
    """sheets: [(name, cells or a function giving them)]."""
    want, box = _split_part(part)
    names = [n for n, _ in sheets]
    if want and want not in names:
        lower = {n.lower(): n for n in names}
        if want.lower() not in lower:
            raise Failed(f"no sheet {want!r} - the sheets are: {', '.join(names)}")
        want = lower[want.lower()]
    chosen = [(n, c) for n, c in sheets if n == want] if want else sheets[:1] if box else sheets
    head = f"Sheets: {', '.join(names)}\n\n" if len(names) > 1 else ""
    return head + "\n\n".join(_show_sheet(n, c() if callable(c) else c, box) for n, c in chosen)


def _read_pptx(z, part):
    pres = _xml(z, "ppt/presentation.xml")
    if pres is None:
        raise Failed("no ppt/presentation.xml - not a PowerPoint file")
    rels = _rels(z, "ppt/presentation.xml")
    slides = [rels[s.get(_q(R, "id"))][0] for s in pres.iter(_q(P, "sldId")) if s.get(_q(R, "id")) in rels]
    pick = _pages(part, len(slides))
    out = []
    for n in pick:
        path = slides[n - 1]
        root = _xml(z, path)
        text = "\n".join(t for t in ("".join(r.text or "" for r in p.iter(_q(A, "t"))).strip()
                                      for p in root.iter(_q(A, "p"))) if t) if root is not None else ""
        notes = ""
        for target, kind in _rels(z, path).values():
            if kind.endswith("/notesSlide"):
                nroot = _xml(z, target)
                if nroot is not None:
                    notes = "\n".join(t for t in ("".join(r.text or "" for r in p.iter(_q(A, "t"))).strip()
                                                   for p in nroot.iter(_q(A, "p"))) if t and not t.isdigit())
        out.append(f"## Slide {n}\n{text or '(no text)'}" + (f"\nNotes: {notes}" if notes else ""))
    return f"{len(slides)} slides\n\n" + "\n\n".join(out)


def _read_odp(z, part):
    root = _xml(z, "content.xml")
    if root is None:
        raise Failed("no content.xml - not an OpenDocument file")
    pages = list(root.iter(_q(DRW, "page")))
    out = []
    for n in _pages(part, len(pages)):
        page = pages[n - 1]
        notes_el = page.find(_q(PRS, "notes"))
        notes = "\n".join(_odf_text(p).strip() for p in notes_el.iter(_q(TXT, "p"))) if notes_el is not None else ""
        text = "\n".join(t for t in (_odf_text(p).strip() for frame in page if frame.tag != _q(PRS, "notes")
                                     for p in frame.iter(_q(TXT, "p"))) if t)
        out.append(f"## Slide {n}\n{text or '(no text)'}" + (f"\nNotes: {notes.strip()}" if notes.strip() else ""))
    return f"{len(pages)} slides\n\n" + "\n\n".join(out)


def _pages(part, total):
    """'3-5' or '2' or '' -> page numbers (1-based) that exist."""
    m = re.match(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$", str(part or ""))
    if not m:
        return list(range(1, total + 1))
    a, b = int(m[1]), int(m[2] or m[1])
    return [n for n in range(min(a, b), max(a, b) + 1) if 1 <= n <= total]


def _read_pdf(path, part):
    try:
        import pypdf
    except ImportError:
        pypdf = None
    if pypdf:
        reader = pypdf.PdfReader(path)
        total = len(reader.pages)
        out, size = [], 0
        for n in _pages(part, total):
            text = (reader.pages[n - 1].extract_text() or "").strip()
            out.append(f"## Page {n}\n{text}")
            size += len(text)
            if not part and size > MAX_PDF_CHARS and n < total:
                out.append(f"[pages {n + 1}-{total} not read: ask for pages, like {n + 1}-{min(total, n + 10)}]")
                break
        return f"{total} pages\n\n" + "\n\n".join(out)
    tool_ = shutil.which("pdftotext")
    if not tool_:
        raise Failed("reading PDFs needs pypdf (pip install pypdf) or pdftotext (poppler-utils)")
    args = [tool_, "-layout"]
    m = re.match(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$", str(part or ""))
    if m:
        args += ["-f", m[1], "-l", m[2] or m[1]]
    done = subprocess.run(args + [path, "-"], capture_output=True, timeout=120)
    return done.stdout.decode("utf-8", "replace").replace("\f", "\n\n")


def read(full, part=""):
    """An office file as text for the model. Raises Failed."""
    ext = os.path.splitext(full)[1].lower()
    if os.path.getsize(full) > MAX_FILE:
        raise Failed(f"it's {os.path.getsize(full) // 1048576} MB - too big to read (limit {MAX_FILE // 1048576} MB)")
    if ext == ".pdf":
        return _read_pdf(full, part)
    if ext in (".doc", ".xls", ".ppt", ".rtf"):
        kind = {".doc": "docx", ".rtf": "docx", ".xls": "xlsx", ".ppt": "pptx"}[ext]
        with tempfile.TemporaryDirectory() as tmp:
            return read(_convert(full, kind, tmp), part)
    try:
        with zipfile.ZipFile(full) as z:
            if ext in (".docx", ".docm"):
                return _read_docx(z)
            if ext == ".odt":
                return _read_odt(z)
            if ext in (".xlsx", ".xlsm"):
                return _read_book([(n, (lambda p=p: _xlsx_cells(z, p))) for n, p in _xlsx_sheets(z)], part)
            if ext == ".ods":
                return _read_book(_ods_sheets(z), part)
            if ext == ".pptx":
                return _read_pptx(z, part)
            if ext == ".odp":
                return _read_odp(z, part)
    except zipfile.BadZipFile:
        raise Failed(f"it isn't a valid {ext} file (not a zip inside)")
    except ET.ParseError as e:
        raise Failed(f"its XML is damaged: {e}")
    raise Failed(f"{ext} isn't a format read here")


# ---------------------------------------------------------------------------
# Writing: the markdown subset
# ---------------------------------------------------------------------------
_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_INLINE = re.compile(r"(\*\*[^*\n]+\*\*|(?<![\w*])\*[^*\s][^*\n]*\*(?![\w*]))")


def _x(text):
    return escape(_BAD_XML.sub("", str(text)))


def _runs(text):
    """'a **b** *c*' -> [(text, bold, italic)]."""
    out = []
    for piece in _INLINE.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            out.append((piece[2:-2], True, False))
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            out.append((piece[1:-1], False, True))
        else:
            out.append((piece, False, False))
    return out


def blocks(content):
    """[('h', level, text) | ('p', text) | ('li', mark, text) | ('table', rows)]."""
    out, para, table = [], [], []

    def flush():
        if para:
            out.append(("p", " ".join(para)))
            para.clear()
        if table:
            out.append(("table", [r[:] for r in table]))
            table.clear()

    for line in str(content or "").splitlines():
        s = line.strip()
        if s.startswith("|"):
            if para:
                out.append(("p", " ".join(para)))
                para.clear()
            if not re.fullmatch(r"\|?[\s:|-]*-[\s:|-]*\|?", s):
                table.append([c.strip() for c in s.strip().strip("|").split("|")])
            continue
        if table:
            flush()
        m = re.match(r"(#{1,6})\s+(.*)", s)
        b = re.match(r"[-*•]\s+(.*)", s)
        n = re.match(r"(\d{1,3})[.)]\s+(.*)", s)
        if not s or re.fullmatch(r"([-*_])(\s*\1){2,}", s):     # a blank line, or a --- rule
            flush()
        elif m:
            flush()
            out.append(("h", min(len(m[1]), 3), m[2]))
        elif b and not s.startswith("**"):
            flush()
            out.append(("li", "•", b[1]))
        elif n:
            flush()
            out.append(("li", n[1] + ".", n[2]))
        else:
            para.append(s)
    flush()
    return out


# ---------------------------------------------------------------------------
# .docx
# ---------------------------------------------------------------------------
_DOCX_STYLES = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W}">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" w:eastAsia="Calibri"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="360" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="200" w:after="60"/><w:outlineLvl w:val="2"/></w:pPr><w:rPr><w:b/><w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:after="60"/><w:ind w:left="720" w:hanging="360"/></w:pPr></w:style>
<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/></w:tblBorders><w:tblCellMar><w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>"""


def _w_runs(text, bold=False):
    out = []
    for t, b, i in _runs(text):
        props = ("<w:b/>" if b or bold else "") + ("<w:i/>" if i else "")
        out.append(f'<w:r>{"<w:rPr>" + props + "</w:rPr>" if props else ""}'
                   f'<w:t xml:space="preserve">{_x(t)}</w:t></w:r>')
    return "".join(out)


def make_docx(content):
    body = []
    for b in blocks(content):
        if b[0] == "h":
            body.append(f'<w:p><w:pPr><w:pStyle w:val="Heading{b[1]}"/></w:pPr>{_w_runs(b[2])}</w:p>')
        elif b[0] == "li":
            body.append(f'<w:p><w:pPr><w:pStyle w:val="ListParagraph"/></w:pPr>'
                        f'<w:r><w:t xml:space="preserve">{_x(b[1])}</w:t></w:r><w:r><w:tab/></w:r>{_w_runs(b[2])}</w:p>')
        elif b[0] == "p":
            body.append(f"<w:p>{_w_runs(b[1])}</w:p>")
        else:
            rows = b[1]
            width = max(len(r) for r in rows)
            col = 9000 // width
            xml = ['<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="0" w:type="auto"/></w:tblPr><w:tblGrid>'
                   + f'<w:gridCol w:w="{col}"/>' * width + "</w:tblGrid>"]
            for n, row in enumerate(rows):
                cells = "".join(f'<w:tc><w:tcPr><w:tcW w:w="{col}" w:type="dxa"/></w:tcPr>'
                                f'<w:p><w:pPr><w:spacing w:after="0"/></w:pPr>{_w_runs(c, bold=n == 0)}</w:p></w:tc>'
                                for c in row + [""] * (width - len(row)))
                xml.append(f"<w:tr>{cells}</w:tr>")
            body.append("".join(xml) + "</w:tbl><w:p/>")
    doc = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="{W}"><w:body>'
           + "".join(body or ["<w:p/>"])
           + '<w:sectPr><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
             'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>')
    return _zip({
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
            "</Types>",
        "_rels/.rels": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{PR}">'
            f'<Relationship Id="rId1" Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{PR}">'
            f'<Relationship Id="rId1" Type="{R}/styles" Target="styles.xml"/></Relationships>',
        "word/document.xml": doc,
        "word/styles.xml": _DOCX_STYLES,
    })


def _zip(parts, mimetype=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if mimetype:    # ODF: first, and not compressed
            z.writestr(zipfile.ZipInfo("mimetype"), mimetype, compress_type=zipfile.ZIP_STORED)
        for name, data in parts.items():
            z.writestr(name, data)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# .odt
# ---------------------------------------------------------------------------
_ODF_NS = (f'xmlns:office="{OFF}" xmlns:text="{TXT}" xmlns:table="{TBL}" '
           'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
           'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
           'xmlns:of="urn:oasis:names:tc:opendocument:xmlns:of:1.2" office:version="1.3"')


def _manifest(kind, styles=False):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest '
            'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
            f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{kind}"/>'
            '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
            + ('<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>' if styles else "")
            + "</manifest:manifest>")


def _t_runs(text, bold=False):
    out = []
    for t, b, i in _runs(text):
        name = ("B" if b or bold else "") + ("I" if i else "")
        out.append(f'<text:span text:style-name="{name}">{_x(t)}</text:span>' if name else _x(t))
    return "".join(out)


def make_odt(content):
    body, tables = [], 0
    for b in blocks(content):
        if b[0] == "h":
            body.append(f'<text:h text:style-name="H{b[1]}" text:outline-level="{b[1]}">{_t_runs(b[2])}</text:h>')
        elif b[0] == "li":
            body.append(f'<text:p text:style-name="LI">{_x(b[1])} {_t_runs(b[2])}</text:p>')
        elif b[0] == "p":
            body.append(f'<text:p text:style-name="P">{_t_runs(b[1])}</text:p>')
        else:
            tables += 1
            rows = b[1]
            width = max(len(r) for r in rows)
            xml = [f'<table:table table:name="Table{tables}" table:style-name="TB">'
                   f'<table:table-column table:number-columns-repeated="{width}"/>']
            for n, row in enumerate(rows):
                xml.append("<table:table-row>" + "".join(
                    f'<table:table-cell table:style-name="TC" office:value-type="string">'
                    f'<text:p text:style-name="TP">{_t_runs(c, bold=n == 0)}</text:p></table:table-cell>'
                    for c in row + [""] * (width - len(row))) + "</table:table-row>")
            body.append("".join(xml) + "</table:table>")
    bold = 'fo:font-weight="bold" style:font-weight-asian="bold" style:font-weight-complex="bold"'
    italic = 'fo:font-style="italic" style:font-style-asian="italic" style:font-style-complex="italic"'
    head = "".join(
        f'<style:style style:name="H{n}" style:family="paragraph" style:default-outline-level="{n}">'
        f'<style:paragraph-properties fo:margin-top="{top}cm" fo:margin-bottom="0.2cm" fo:keep-with-next="always"/>'
        f'<style:text-properties fo:font-size="{size}pt" {bold}/></style:style>'
        for n, size, top in ((1, 16, 0.5), (2, 14, 0.4), (3, 12, 0.3)))
    content_xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<office:document-content {_ODF_NS}>'
        "<office:automatic-styles>"
        f'<style:style style:name="B" style:family="text"><style:text-properties {bold}/></style:style>'
        f'<style:style style:name="I" style:family="text"><style:text-properties {italic}/></style:style>'
        f'<style:style style:name="BI" style:family="text"><style:text-properties {bold} {italic}/></style:style>'
        '<style:style style:name="P" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.25cm"/></style:style>'
        '<style:style style:name="TP" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0cm"/></style:style>'
        '<style:style style:name="LI" style:family="paragraph"><style:paragraph-properties fo:margin-left="0.9cm" '
        'fo:text-indent="-0.45cm" fo:margin-bottom="0.1cm"/></style:style>'
        + head +
        '<style:style style:name="TB" style:family="table"><style:table-properties table:align="margins" '
        'fo:margin-bottom="0.3cm"/></style:style>'
        '<style:style style:name="TC" style:family="table-cell"><style:table-cell-properties fo:padding="0.1cm" '
        'fo:border="0.5pt solid #000000"/></style:style>'
        "</office:automatic-styles><office:body><office:text>"
        + "".join(body or ['<text:p text:style-name="P"/>'])
        + "</office:text></office:body></office:document-content>")
    styles_xml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<office:document-styles {_ODF_NS}><office:styles>'
                  '<style:default-style style:family="paragraph"><style:text-properties fo:font-family="Calibri" '
                  'style:font-family-generic="swiss" fo:font-size="11pt"/></style:default-style>'
                  "</office:styles></office:document-styles>")
    kind = "application/vnd.oasis.opendocument.text"
    return _zip({"META-INF/manifest.xml": _manifest(kind, styles=True), "content.xml": content_xml,
                 "styles.xml": styles_xml}, mimetype=kind)


# ---------------------------------------------------------------------------
# Spreadsheets
# ---------------------------------------------------------------------------
_NUM = re.compile(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?")


def _cell(v):
    """('n', number) | ('f', formula without =) | ('b', bool) | ('s', text) | None."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return ("b", v)
    if isinstance(v, (int, float)):
        return ("n", v)
    s = str(v)
    if s.startswith("=") and len(s) > 1:
        return ("f", s[1:])
    if _NUM.fullmatch(s.strip()):
        return ("n", float(s) if "." in s else int(s))
    return ("s", s)


def _book(rows, sheets):
    """[(sheet name, rows)] from either argument."""
    if sheets:
        if not isinstance(sheets, dict):
            raise Failed("sheets must be an object: {\"Sheet name\": [[...], ...]}")
        out = list(sheets.items())
    elif rows:
        out = [("Sheet1", rows)]
    else:
        raise Failed("a spreadsheet needs rows (a list of rows) or sheets")
    clean, seen = [], set()
    for name, rs in out:
        name = re.sub(r"[\[\]:*?/\\]", "", str(name)).strip()[:31] or f"Sheet{len(clean) + 1}"
        while name.lower() in seen:
            name = (name[:28] + f" {len(seen) + 1}")[:31]
        seen.add(name.lower())
        if not isinstance(rs, list) or not all(isinstance(r, list) for r in rs):
            raise Failed(f"sheet {name!r}: rows must be a list of lists, like [[\"Item\", \"Price\"], [\"Tea\", 4.5]]")
        clean.append((name, rs))
    return clean


def _header(rs):
    return bool(rs) and len(rs) > 1 and all(_cell(c) is None or _cell(c)[0] == "s" for c in rs[0])


def make_xlsx(book):
    sheets_xml = []
    for name, rs in book:
        bold = _header(rs)
        widths = {}
        rows_xml = []
        for r, row in enumerate(rs, 1):
            cells = []
            for c, v in enumerate(row, 1):
                cell = _cell(v)
                if cell is None:
                    continue
                ref, style = f"{col_letters(c)}{r}", ' s="1"' if bold and r == 1 else ""
                widths[c] = max(widths.get(c, 0), len(str(v)))
                if cell[0] == "n":
                    cells.append(f'<c r="{ref}"{style}><v>{cell[1]}</v></c>')
                elif cell[0] == "b":
                    cells.append(f'<c r="{ref}"{style} t="b"><v>{int(cell[1])}</v></c>')
                elif cell[0] == "f":
                    cells.append(f'<c r="{ref}"{style}><f>{_x(cell[1])}</f></c>')
                else:
                    cells.append(f'<c r="{ref}"{style} t="inlineStr"><is><t xml:space="preserve">{_x(cell[1])}</t></is></c>')
            if cells:
                rows_xml.append(f'<row r="{r}">{"".join(cells)}</row>')
        cols = "".join(f'<col min="{c}" max="{c}" width="{min(60, max(9, w + 2))}" customWidth="1"/>'
                       for c, w in sorted(widths.items()))
        sheets_xml.append(f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="{S}">'
                          + (f"<cols>{cols}</cols>" if cols else "")
                          + f'<sheetData>{"".join(rows_xml)}</sheetData></worksheet>')
    n = len(book)
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                      'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                      for i in range(1, n + 1)) + "</Types>",
        "_rels/.rels": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{PR}">'
            f'<Relationship Id="rId1" Type="{R}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="{S}" xmlns:r="{R}"><sheets>'
            + "".join(f'<sheet name={quoteattr(name)} sheetId="{i}" r:id="rId{i}"/>' for i, (name, _) in enumerate(book, 1))
            + '</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>',
        "xl/_rels/workbook.xml.rels": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{PR}">'
            + "".join(f'<Relationship Id="rId{i}" Type="{R}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, n + 1))
            + f'<Relationship Id="rId{n + 1}" Type="{R}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="{S}">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
    }
    for i, xml in enumerate(sheets_xml, 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = xml
    return _zip(parts)


_XL_REF = re.compile(r"(?<![\w.$])(?:(?:'([^']+)'|([A-Za-z_][\w.]*))!)?(\$?[A-Za-z]{1,3}\$?\d+)"
                     r"(?::(\$?[A-Za-z]{1,3}\$?\d+))?(?![\w(])")


def openformula(formula):
    """Excel's SUM(A1:B2, Sheet2!C3) as ODF's of:=SUM([.A1:.B2]; [Sheet2.C3])."""
    out = []
    for n, piece in enumerate(re.split(r'("[^"]*")', formula)):
        if n % 2:
            out.append(piece)
            continue

        def ref(m):
            sheet = m[1] or m[2] or ""
            if sheet and not re.fullmatch(r"\w+", sheet):
                sheet = "'" + sheet.replace("'", "''") + "'"
            return f"[{sheet}.{m[3]}" + (f":{sheet}.{m[4]}" if m[4] else "") + "]"

        out.append(_XL_REF.sub(ref, piece).replace(",", ";"))
    return "of:=" + "".join(out)


def make_ods(book):
    bold = 'fo:font-weight="bold" style:font-weight-asian="bold" style:font-weight-complex="bold"'
    tables = []
    for name, rs in book:
        head = _header(rs)
        width = max((len(r) for r in rs), default=1) or 1
        xml = [f'<table:table table:name={quoteattr(name)}><table:table-column table:number-columns-repeated="{width}"/>']
        for r, row in enumerate(rs, 1):
            cells = []
            for v in list(row) + [None] * (width - len(row)):
                cell = _cell(v)
                style = ' table:style-name="HB"' if head and r == 1 else ""
                if cell is None:
                    cells.append("<table:table-cell/>")
                elif cell[0] == "n":
                    cells.append(f'<table:table-cell{style} office:value-type="float" office:value="{cell[1]}">'
                                 f"<text:p>{cell[1]}</text:p></table:table-cell>")
                elif cell[0] == "b":
                    val = "true" if cell[1] else "false"
                    cells.append(f'<table:table-cell{style} office:value-type="boolean" office:boolean-value="{val}">'
                                 f"<text:p>{val.upper()}</text:p></table:table-cell>")
                elif cell[0] == "f":
                    # no stored result, so the spreadsheet works it out on opening
                    cells.append(f'<table:table-cell{style} table:formula={quoteattr(openformula(cell[1]))}/>')
                else:
                    lines = "".join(f"<text:p>{_x(t)}</text:p>" for t in str(cell[1]).splitlines() or [""])
                    cells.append(f'<table:table-cell{style} office:value-type="string">{lines}</table:table-cell>')
            xml.append("<table:table-row>" + "".join(cells) + "</table:table-row>")
        tables.append("".join(xml) + "</table:table>")
    content_xml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<office:document-content {_ODF_NS}>'
                   f'<office:automatic-styles><style:style style:name="HB" style:family="table-cell">'
                   f"<style:text-properties {bold}/></style:style></office:automatic-styles>"
                   "<office:body><office:spreadsheet>" + "".join(tables)
                   + "</office:spreadsheet></office:body></office:document-content>")
    kind = "application/vnd.oasis.opendocument.spreadsheet"
    return _zip({"META-INF/manifest.xml": _manifest(kind), "content.xml": content_xml}, mimetype=kind)


def make_csv(book):
    if len(book) > 1:
        raise Failed("a .csv holds one sheet - pass rows, or save as .xlsx / .ods for several")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for row in book[0][1]:
        writer.writerow(["" if v is None else v for v in row])
    return buf.getvalue().encode("utf-8")


# ---------------------------------------------------------------------------
# Templates: {{field}} placeholders, filled in place
# ---------------------------------------------------------------------------
FIELD = re.compile(r"\{\{\s*([A-Za-z0-9_][A-Za-z0-9 _.-]{0,39}?)\s*\}\}")
TEMPLATE_KINDS = (".docx", ".odt", ".xlsx", ".ods")
_W_T = re.compile(r"(<w:t(?:\s[^>]*)?>)([^<]*)</w:t>")
_X_T = re.compile(r"(<t(?:\s[^>]*)?>)([^<]*)</t>")
# a tag, with quoted attribute values that may hold > (an ODF formula's IF([.A1]>3; ...))
_TAG = re.compile(r"""<(?:[^>"']|"[^"]*"|'[^']*')*>""")
_UNESC = {"&quot;": '"', "&apos;": "'"}
_NL = ""     # a line break in a value, until it's written as the format's own
_NEWLINE = {".docx": '</w:t><w:br/><w:t xml:space="preserve">', ".xlsx": "\n"}   # ODF: a line-break element


def key(name):
    return re.sub(r"[\s_.-]+", "_", str(name).strip().lower())


def _nodes(xml, ext):
    """The text nodes placeholders can be in: [(opening tag start, text start, text end)].
    Word's w:t runs, a spreadsheet's t strings, or any text between ODF tags."""
    from xml.sax.saxutils import unescape

    if ext in (".docx", ".xlsx"):
        found = [(m.start(1), m.start(2), m.end(2)) for m in (_W_T if ext == ".docx" else _X_T).finditer(xml)]
    else:
        found, last = [], 0
        for m in _TAG.finditer(xml):
            if m.start() > last:
                found.append((last, last, m.start()))
            last = m.end()
    return found, [unescape(xml[a:b], _UNESC) for _, a, b in found]


def _fill_nodes(xml, ext, fields, used):
    """Placeholders in xml's text nodes, filled from fields, even where an
    editor split one across runs ({{na</w:t>...<w:t>me}}). Only the nodes
    that change are rewritten; the rest of the file stays byte for byte."""
    from bisect import bisect_right

    nodes, texts = _nodes(xml, ext)
    joined = "".join(texts)
    hits = [m for m in FIELD.finditer(joined) if key(m[1]) in fields] if "{{" in joined else []
    if not hits:
        return xml
    before = list(texts)
    starts, pos = [], 0
    for t in texts:
        starts.append(pos)
        pos += len(t)
    for m in reversed(hits):          # from the end, so earlier offsets still hold
        used.add(key(m[1]))
        value = str(fields[key(m[1])]).replace("\r\n", "\n").replace("\n", _NL)
        i, j = bisect_right(starts, m.start()) - 1, bisect_right(starts, m.end() - 1) - 1
        a, b = m.start() - starts[i], m.end() - starts[j]
        if i == j:
            texts[i] = texts[i][:a] + value + texts[i][b:]
        else:
            tail = texts[j][b:]
            texts[i] = texts[i][:a] + value
            for k in range(i + 1, j):
                texts[k] = ""
            texts[j] = tail
    newline = _NEWLINE.get(ext, "<text:line-break/>")
    out, last = [], 0
    for (tag, a, b), text, was in zip(nodes, texts, before):
        if text == was:
            continue
        if ext == ".docx":       # Word drops a run's edge spaces without it
            out.append(xml[last:tag] + '<w:t xml:space="preserve">')
        else:
            out.append(xml[last:a])
        out.append(_x(text).replace(_NL, newline))
        last = b
    return "".join(out) + xml[last:]


def _numeric(fields, name):
    cell = _cell(fields.get(key(name)))
    return cell[1] if cell and cell[0] == "n" else None


def _fill_xlsx_numbers(parts, fields, used):
    """A shared string that is only {{field}}, with a number for it: the cells
    using it become that number, so formulas over them add up."""
    sst = parts.get("xl/sharedStrings.xml")
    if not sst:
        return
    nums = {}
    # every <si>, empty ones included: a cell names its string by position
    for i, m in enumerate(re.finditer(r"<si(?:\s[^>]*)?(?:/>|>(.*?)</si>)", sst, re.S)):
        text = "".join(t[2] for t in _X_T.finditer(m[1] or ""))
        whole = FIELD.fullmatch(text.strip())
        if whole and _numeric(fields, whole[1]) is not None:
            nums[str(i)] = (_numeric(fields, whole[1]), key(whole[1]))
    if not nums:
        return

    def swap(m):
        hit = nums.get(m[3])
        if not hit:
            return m[0]
        used.add(hit[1])
        return f"<c {m[1].strip()}{m[2]}><v>{hit[0]}</v></c>"

    for name in list(parts):
        if name.startswith("xl/worksheets/") and name.endswith(".xml"):
            parts[name] = re.sub(r'<c\s([^>]*?)\s*\bt="s"([^>]*)>\s*<v>(\d+)</v>\s*</c>', swap, parts[name])


def _fill_ods_numbers(xml, fields, used):
    """The .ods version: a string cell that is only {{field}} becomes a number cell."""
    def swap(m):
        value = _numeric(fields, m[3])
        if value is None:
            return m[0]
        used.add(key(m[3]))
        attrs = (m[1] + m[2]).replace('calcext:value-type="string"', 'calcext:value-type="float"')
        return (f'<table:table-cell{attrs} office:value-type="float" office:value="{value}">'
                f"<text:p>{value}</text:p></table:table-cell>")

    return re.sub(r'<table:table-cell([^>]*?)\s*office:value-type="string"([^>]*)>\s*'
                  r"<text:p>\s*\{\{\s*([A-Za-z0-9_][A-Za-z0-9 _.-]{0,39}?)\s*\}\}\s*</text:p>\s*</table:table-cell>",
                  swap, xml)


def _template_parts(ext, names):
    if ext == ".docx":
        return [n for n in names if re.fullmatch(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml", n)]
    if ext == ".xlsx":
        return [n for n in names if n == "xl/sharedStrings.xml" or re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)]
    return [n for n in names if n in ("content.xml", "styles.xml")]


def _found(parts, ext):
    """The {{field}} names in these parts, in order, once each."""
    seen = {}
    for xml in parts:
        for m in FIELD.finditer("".join(_nodes(xml, ext)[1])):
            seen.setdefault(key(m[1]), m[1].strip())
    return list(seen.values())


def placeholders(path):
    ext = os.path.splitext(path)[1].lower()
    with zipfile.ZipFile(path) as z:
        return _found([(_part(z, n) or b"").decode("utf-8", "replace") for n in _template_parts(ext, z.namelist())], ext)


def _recalc(wb):
    """workbook.xml set to work its formulas out again on opening: the values a
    template stored were for its placeholders."""
    if not wb or "fullCalcOnLoad" in wb:
        return wb
    if "<calcPr" in wb:
        return wb.replace("<calcPr", '<calcPr fullCalcOnLoad="1"', 1)
    at = [wb.find(t) for t in ("<oleSize", "<customWorkbookViews", "<pivotCaches", "<smartTagPr",
                               "<webPublishing", "<fileRecoveryPr", "<webPublishObjects", "<extLst", "</workbook>")]
    at = min((i for i in at if i >= 0), default=-1)
    return wb[:at] + '<calcPr fullCalcOnLoad="1"/>' + wb[at:] if at >= 0 else wb


def _drop_results(xml, ext):
    """Formula cells without their stored results: those were worked out from
    the placeholders. The spreadsheet works them out again on opening, and
    read_file shows the formula rather than a stale #VALUE!."""
    if ext == ".xlsx":
        return re.sub(r"(<f(?:\s[^>]*)?(?:/>|>[^<]*</f>))\s*<v>[^<]*</v>", r"\1", xml)

    def bare(m):
        tag = re.sub(r'\s(?:office:(?:value|date-value|time-value|boolean-value|string-value|value-type)'
                     r'|calcext:value-type)="[^"]*"', "", m[1])
        return tag + "/>"

    return re.sub(r"""(<table:table-cell\b(?:[^>"']|"[^"]*"|'[^']*')*?\btable:formula=(?:"[^"]*"|'[^']*')"""
                  r"""(?:[^>"'/]|"[^"]*"|'[^']*')*)(?:/>|>.*?</table:table-cell>)""", bare, xml, flags=re.S)


def fill(path, fields):
    """(the filled template's bytes, fields used, placeholders left)."""
    ext = os.path.splitext(path)[1].lower()
    fields = {key(k): ("" if v is None else v) for k, v in (fields or {}).items()}
    used = set()
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        names = _template_parts(ext, [i.filename for i in infos]) + (["xl/workbook.xml"] if ext == ".xlsx" else [])
        parts = {n: (_part(z, n) or b"").decode("utf-8") for n in names}
        if ext == ".xlsx":
            _fill_xlsx_numbers(parts, fields, used)
            parts["xl/workbook.xml"] = _recalc(parts["xl/workbook.xml"])
        for name in parts:
            if name == "xl/workbook.xml":
                continue
            if ext == ".ods" and name == "content.xml":
                parts[name] = _drop_results(_fill_ods_numbers(parts[name], fields, used), ext)
            elif ext == ".xlsx" and name.startswith("xl/worksheets/"):
                parts[name] = _drop_results(parts[name], ext)
            parts[name] = _fill_nodes(parts[name], ext, fields, used)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as out:
            for info in infos:        # same order and compression; an ODF mimetype stays first and stored
                out.writestr(info, parts[info.filename].encode("utf-8") if info.filename in parts
                             else _part(z, info.filename))
    left = _found([x for n, x in parts.items() if n != "xl/workbook.xml"], ext)
    return buf.getvalue(), used, left


# ---------------------------------------------------------------------------
# Where documents go
# ---------------------------------------------------------------------------
def office_folder():
    return os.path.expanduser(str(getattr(config, "FILES_OFFICE_FOLDER", "") or "~/Documents/Luna"))


def target(path):
    """A bare file name goes in the office folder; anything else is a path as written."""
    path = str(path or "").strip()
    if path and not os.path.dirname(path) and not path.startswith("~"):
        path = os.path.join(office_folder(), path)
    return files.resolve(path)


def find_template(name):
    name = str(name or "").strip()
    if "/" in name or os.sep in name or name.startswith("~"):
        full = files.resolve(name)
        if not os.path.isfile(full):
            raise Failed(f"no template at {files._display(full)}")
    else:
        folder = os.path.join(office_folder(), "templates")
        tries = [name] if os.path.splitext(name)[1] else [name + e for e in TEMPLATE_KINDS]
        found = [os.path.join(folder, t) for t in tries if os.path.isfile(os.path.join(folder, t))]
        if not found:
            try:
                have = sorted(f for f in os.listdir(folder) if f.lower().endswith(TEMPLATE_KINDS))
            except OSError:
                have = []
            raise Failed(f"no template {name!r} in {files._display(folder)}"
                         + (f" - the templates there: {', '.join(have)}" if have else " - it has no templates yet"))
        full = files.resolve(found[0])
    if os.path.splitext(full)[1].lower() not in TEMPLATE_KINDS:
        raise Failed("a template is a .docx, .odt, .xlsx or .ods file")
    return full


def build(full, content="", rows=None, sheets=None, template="", fields=None):
    """(bytes, preview lines for the approval window, a line for the model)."""
    ext = os.path.splitext(full)[1].lower()
    if ext not in WRITES:
        raise Failed(f"write_document makes {' '.join(WRITES)} files - for {ext or 'plain text'} use write_file")
    if template:
        src = find_template(template)
        kind = os.path.splitext(src)[1].lower()
        if ext not in (kind, ".pdf"):
            raise Failed(f"a {kind} template makes a {kind} or a .pdf, not {ext}")
        data, used, left = fill(src, fields)
        given = {key(k) for k in (fields or {})}
        preview = [f"template: {files._display(src)}", ""] + [f"{k}: {v}" for k, v in (fields or {}).items()]
        report = (f"Filled from {os.path.basename(src)}."
                  + (f" Placeholders left unfilled: {', '.join(left)} - ask the user for them." if left else "")
                  + (f" Not in the template, so unused: {', '.join(sorted(given - used))}." if given - used else ""))
        if left:
            preview += ["", "left unfilled: " + ", ".join(left)]
    elif rows or sheets:
        book = _book(rows, sheets)
        kind = ext if ext in SHEETS else ".xlsx"
        data = {".xlsx": make_xlsx, ".ods": make_ods, ".csv": make_csv}[kind](book)
        preview = []
        for name, rs in book:
            preview.append(f"{name}: {len(rs)} rows")
            preview += ["  " + " | ".join("" if c is None else str(c) for c in r) for r in rs[:8]]
            if len(rs) > 8:
                preview.append(f"  ... {len(rs) - 8} more rows")
        report = f"{sum(len(rs) for _, rs in book)} rows in {len(book)} sheet{'s' if len(book) != 1 else ''}."
    elif str(content or "").strip():
        if ext in SHEETS:
            raise Failed(f"a {ext} needs rows (a list of rows), not text")
        kind = ext if ext in (".docx", ".odt") else ".odt"
        data = (make_docx if kind == ".docx" else make_odt)(content)
        preview = str(content).splitlines()
        report = f"{len(blocks(content))} blocks (headings, paragraphs, list items, tables)."
    else:
        raise Failed("nothing to write: give content (text), rows / sheets (a spreadsheet), or a template")
    if ext == ".pdf":
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, os.path.splitext(os.path.basename(full))[0] + kind)
            with open(src, "wb") as f:
                f.write(data)
            with open(_convert(src, "pdf", tmp), "rb") as f:
                data = f.read()
    return data, preview, report


@tool(
    "write_document",
    "Create an office document: .docx or .odt (from text), .xlsx, .ods or .csv "
    "(from rows), or .pdf (from either). Or fill a template that has {{field}} "
    "placeholders. Use real values only: for anything you don't have, leave the "
    "field out and ask the user. The user approves the write like write_file. "
    "A template with no fields given returns its field names and writes nothing.",
    {
        "path": {"type": "string",
                 "description": "Where to save, ending in .docx .odt .xlsx .ods .csv or .pdf. "
                                "A bare file name (invoice-42.pdf) goes in the office folder."},
        "content": {"type": "string",
                    "description": "For a document: the text. # Heading (up to ###), - bullet, 1. numbered, "
                                   "| table | rows | (first row is the header), **bold**, *italic*. "
                                   "A blank line starts a new paragraph."},
        "rows": {"type": "array", "items": {"type": "array", "items": {}},
                 "description": "For a spreadsheet: rows of cells, first row the headings, e.g. "
                                "[[\"Item\", \"Qty\", \"Price\"], [\"Tea\", 2, 4.5], [\"Total\", \"\", \"=SUM(C2:C2)\"]]. "
                                "Text starting with = is a formula."},
        "sheets": {"type": "object",
                   "description": "Several sheets instead of rows: {\"Sheet name\": rows, ...}."},
        "template": {"type": "string",
                     "description": "A template's name in the office folder's templates/ (invoice), or a path."},
        "fields": {"type": "object",
                   "description": "Values for the template's {{placeholders}}: {\"client\": \"...\", \"total\": 120}."},
    },
    required=("path",),
    available=lambda: files._can_write(),
    why=lambda: files._why_write(),
    plans=r"\b(?:make|create|write|draft|fill(?:\s+in|\s+out)?|generate|save)\s+(?:a\s+|an\s+|the\s+|that\s+|this\s+)?"
          r"(?:\w+\s+){0,3}(?:document|docx|spreadsheet|sheet|xlsx|invoice|letter|pdf|template|odt|ods)\b",
)
def _write_document(path, content="", rows=None, sheets=None, template="", fields=None):
    try:
        full = target(path)
        if template and not fields:
            names = placeholders(find_template(template))
            return (f"Template {template} has these fields: {', '.join(names)}. Call again with fields - "
                    "real values only; ask the user for any you don't have." if names
                    else f"Template {template} has no {{{{field}}}} placeholders.")
        if os.path.isdir(full):
            return f"Refused: {files._display(full)} is a folder"
        if len(str(content or "").encode("utf-8")) > files.MAX_WRITE_BYTES:
            return "Refused: that's over the write size limit"
        data, preview, report = build(full, content, rows, sheets, template, fields)
    except files.Refused as e:
        return f"Refused: {e}"
    except (Failed, zipfile.BadZipFile, ET.ParseError, UnicodeDecodeError) as e:
        return f"Couldn't make {os.path.basename(str(path))}: {e}"
    exists = os.path.isfile(full)
    parent = os.path.dirname(full)
    notes = [f"{len(data) // 1024 + 1} KB"]
    if exists:
        notes.append(f"replaces {os.path.getsize(full) // 1024 + 1} KB")
    if not os.path.isdir(parent):
        notes.append(f"creates folder {files._display(parent)}/")
    action = "overwrite" if exists else "create"
    if not files._ask(action, full, preview or ["(empty)"], note=", ".join(notes)):
        files._note_denied()
        return f"Denied by the user - {files._display(full)} was not written. Do not retry."
    temp = os.path.join(parent, f".{os.path.basename(full)}.luna-tmp")
    try:
        os.makedirs(parent, exist_ok=True)
        with open(temp, "wb") as f:
            f.write(data)
        os.replace(temp, full)
    except OSError as e:
        return f"Couldn't write {files._display(full)}: {e.strerror}"
    finally:
        if os.path.exists(temp):
            try:
                os.remove(temp)
            except OSError:
                pass
    logbook.info("files", "%s %s (%d bytes)", action, full, len(data))
    return f"{'Replaced' if exists else 'Wrote'} {files._display(full)}. {report}"
