"""Office documents: read_file on .docx .odt .xlsx .ods .pptx, and
write_document making them from text, rows or a {{field}} template
(tools/documents.py)."""
import io
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

import config  # noqa: E402
from tools import documents as d  # noqa: E402
from tools import files  # noqa: E402

TEXT = """# Quote for Ryan

Thanks for asking. **Total** is below, *before* tax.

- Labour
- Parts
1. First step

| Item | Qty | Price |
|---|---|---|
| Fan | 2 | 15 |
"""


def zip_replace(data, name, change):
    src, buf = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for info in src.infolist():
            body = src.read(info.filename)
            out.writestr(info, change(body.decode()).encode() if info.filename == name else body)
    return buf.getvalue()


class Home(unittest.TestCase):
    """A temporary home, so nothing lands in the real one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self.tmp.name)
        self.patches = [mock.patch.object(files, "HOME", self.home),
                        mock.patch.dict(os.environ, {"HOME": self.home, "USERPROFILE": self.home}),
                        mock.patch.object(config, "FILES_OFFICE_FOLDER", os.path.join(self.home, "office"), create=True),
                        mock.patch.object(config, "FILES_ENABLED", True),
                        mock.patch.object(config, "FILES_READ", "allow", create=True)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def save(self, name, data):
        path = os.path.join(self.home, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def write(self, **kw):
        with mock.patch.object(files, "_ask", return_value=True) as ask:
            out = d._write_document(**kw)
        return out, ask


class Documents(Home):
    def test_docx_round_trip(self):
        text = d.read(self.save("q.docx", d.make_docx(TEXT)))
        self.assertIn("# Quote for Ryan", text)
        self.assertIn("Total is below, before tax.", text)
        self.assertIn("- •\tLabour", text)
        self.assertIn("| Fan | 2 | 15 |", text)

    def test_odt_round_trip(self):
        text = d.read(self.save("q.odt", d.make_odt(TEXT)))
        self.assertIn("# Quote for Ryan", text)
        self.assertIn("• Parts", text)
        self.assertIn("1. First step", text)
        self.assertIn("| Item | Qty | Price |", text)
        with zipfile.ZipFile(os.path.join(self.home, "q.odt")) as z:
            first = z.infolist()[0]
            self.assertEqual((first.filename, first.compress_type), ("mimetype", zipfile.ZIP_STORED))

    def test_xlsx_values_formulas_and_ranges(self):
        rows = [["Item", "Qty", "Price"], ["Tea", 2, "4.50"], ["Cups", "3", 2], ["Total", "", "=SUM(C2:C3)"]]
        path = self.save("b.xlsx", d.make_xlsx(d._book(rows, None)))
        text = d.read(path)
        self.assertIn("| 2 | Tea | 2 | 4.5 |", text)
        self.assertIn("| 3 | Cups | 3 | 2 |", text)
        self.assertIn("(=SUM(C2:C3))", text)
        self.assertIn("| row | B |", d.read(path, "B1:B2"))
        self.assertNotIn("Tea", d.read(path, "B1:B2"))
        with self.assertRaises(d.Failed):
            d.read(path, "Nope")

    def test_several_sheets(self):
        path = self.save("s.xlsx", d.make_xlsx(d._book(None, {"Jan": [["a"], [1]], "Feb": [["b"], [2]]})))
        self.assertIn("Sheets: Jan, Feb", d.read(path))
        self.assertIn("## Feb", d.read(path, "feb"))
        self.assertNotIn("## Jan", d.read(path, "Feb"))

    def test_ods_round_trip_and_formula(self):
        self.assertEqual(d.openformula('SUM(A1:B2, Sheet2!C3, \'My Sheet\'!$D$4) & "x,y" & LOG10(A1)'),
                         "of:=SUM([.A1:.B2]; [Sheet2.C3]; ['My Sheet'.$D$4]) & \"x,y\" & LOG10([.A1])")
        path = self.save("b.ods", d.make_ods(d._book([["Item", "Price"], ["Tea", 4.5], ["Total", "=SUM(B2:B2)"]], None)))
        text = d.read(path)
        self.assertIn("| 2 | Tea | 4.5 |", text)
        self.assertIn("| 3 | Total | (=SUM(B2:B2)) |", text)
        self.assertEqual(d._excel("of:=SUM([.A1:.B2]; ['My Sheet'.$C$3]) & \"a;b\""),
                         "=SUM(A1:B2, 'My Sheet'!$C$3) & \"a;b\"")

    def test_csv(self):
        self.assertEqual(d.make_csv(d._book([["a", "b,c"], [1, None]], None)).decode(), 'a,"b,c"\n1,\n')
        with self.assertRaises(d.Failed):
            d.make_csv(d._book(None, {"x": [[1]], "y": [[2]]}))

    def test_pptx(self):
        P, A, R = d.P, d.A, d.R
        rel = "http://schemas.openxmlformats.org/package/2006/relationships"
        parts = {
            "ppt/presentation.xml": f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>'
                                    f'<p:sldId id="256" r:id="rId2"/></p:sldIdLst></p:presentation>',
            "ppt/_rels/presentation.xml.rels": f'<Relationships xmlns="{rel}"><Relationship Id="rId2" '
                                               f'Type="x/slide" Target="slides/slide1.xml"/></Relationships>',
            "ppt/slides/slide1.xml": f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><a:p><a:r><a:t>Hello</a:t></a:r>'
                                     f"<a:r><a:t> there</a:t></a:r></a:p></p:sld>",
            "ppt/slides/_rels/slide1.xml.rels": f'<Relationships xmlns="{rel}"><Relationship Id="rId1" '
                                                f'Type="x/notesSlide" Target="../notesSlides/notesSlide1.xml"/></Relationships>',
            "ppt/notesSlides/notesSlide1.xml": f'<p:notes xmlns:p="{P}" xmlns:a="{A}"><a:p><a:r><a:t>Say hi</a:t>'
                                               f"</a:r></a:p></p:notes>",
        }
        self.assertIn("## Slide 1\nHello there\nNotes: Say hi", d.read(self.save("s.pptx", d._zip(parts))))

    def test_dates_and_wide_sheets(self):
        styles = ('<styleSheet xmlns="%s"><numFmts><numFmt numFmtId="164" formatCode="[$-409]d mmm yyyy;@"/>'
                  '<numFmt numFmtId="165" formatCode="0.00 &quot;days&quot;"/></numFmts><cellXfs>'
                  '<xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="165"/><xf numFmtId="20"/>'
                  '</cellXfs></styleSheet>' % d.S)
        data = zip_replace(d.make_xlsx(d._book([[46000, 46000, 46000, 46000.5, 0.75]], None)), "xl/styles.xml",
                           lambda x: styles)
        data = zip_replace(data, "xl/worksheets/sheet1.xml",
                           lambda x: x.replace('r="B1"', 'r="B1" s="1"').replace('r="C1"', 'r="C1" s="2"')
                           .replace('r="D1"', 'r="D1" s="3"').replace('r="E1"', 'r="E1" s="4"'))
        self.assertIn("| 1 | 46000 | 2025-12-09 | 2025-12-09 | 46000.5 | 18:00 |", d.read(self.save("t.xlsx", data)))
        wide = d.read(self.save("w.xlsx", d.make_xlsx(d._book([list(range(60))], None))))
        self.assertIn("columns to BH not shown", wide)
        self.assertNotIn("| AO", wide.splitlines()[1])

    def test_rules_are_not_paragraphs(self):
        self.assertEqual(d.blocks("a\n\n---\n\nb\n***"), [("p", "a"), ("p", "b")])

    def test_broken_file(self):
        with self.assertRaises(d.Failed):
            d.read(self.save("bad.docx", b"not a zip"))


class Templates(Home):
    def docx(self, body):
        data = zip_replace(d.make_docx("x"), "word/document.xml",
                           lambda x: x.replace("<w:body>", "<w:body>" + body, 1))
        return self.save("office/templates/letter.docx", data)

    def test_split_runs_newlines_and_left_over(self):
        self.docx('<w:p><w:r><w:t>Dear {{cli</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>ent}},</w:t></w:r></w:p>'
                  '<w:p><w:r><w:t>{{ Address }} / {{date}} / {{date}}</w:t></w:r></w:p>')
        self.assertEqual(d.placeholders(d.find_template("letter")), ["client", "Address", "date"])
        data, used, left = d.fill(d.find_template("letter"), {"Client": "Ryan & Co", "address": "1 Main\nLacombe"})
        text = d.read(self.save("out.docx", data))
        self.assertIn("Dear Ryan & Co,", text)
        self.assertIn("1 Main\nLacombe / {{date}}", text)
        self.assertEqual((used, left), ({"client", "address"}, ["date"]))

    def test_tool_lists_fields_then_fills(self):
        self.docx("<w:p><w:r><w:t>Hi {{name}}</w:t></w:r></w:p>")
        out, ask = self.write(path="hi.docx", template="letter")
        self.assertIn("has these fields: name", out)
        ask.assert_not_called()
        out, ask = self.write(path="hi.docx", template="letter", fields={"name": "Ryan", "extra": 1})
        self.assertIn("Wrote", out)
        self.assertIn("unused: extra", out)
        self.assertIn("Hi Ryan", d.read(os.path.join(self.home, "office", "hi.docx")))
        self.assertIn("Couldn't make", self.write(path="hi.xlsx", template="letter", fields={"name": "x"})[0])
        self.assertIn("templates there: letter.docx", self.write(path="x.docx", template="nope", fields={"a": 1})[0])

    def test_odt_and_ods_templates(self):
        self.save("office/templates/t.odt", d.make_odt("Dear {{client}}, see {{ref}}"))
        data, used, left = d.fill(d.find_template("t"), {"client": "Ryan"})
        self.assertIn("Dear Ryan, see {{ref}}", d.read(self.save("o.odt", data)))
        self.assertEqual(left, ["ref"])
        self.save("office/templates/inv.ods", d.make_ods(d._book([["Item", "Price"], ["Tea", "{{price}}"],
                                                                     ["Total", "=SUM(B2:B2)"]], None)))
        data, used, left = d.fill(d.find_template("inv"), {"price": "12.5"})
        xml = zipfile.ZipFile(io.BytesIO(data)).read("content.xml").decode()
        self.assertIn('office:value-type="float" office:value="12.5"', xml)
        self.assertEqual(left, [])

    def test_only_changed_text_is_rewritten(self):
        # an ODF formula with a raw > in its attribute, and text that would be escaped differently
        content = ('<?xml version="1.0"?>\n<office:document-content xmlns:office="o" xmlns:text="t" xmlns:table="b">'
                   '<table:table-cell table:formula="of:=IF([.A1]>3;1;2)"/><text:p>a &gt; b</text:p>'
                   "<text:p>Hi {{name}}</text:p></office:document-content>")
        used = set()
        out = d._fill_nodes(content, ".odt", {"name": "Ryan\nW"}, used)
        self.assertEqual(out, content.replace("Hi {{name}}", "Hi Ryan<text:line-break/>W"))
        self.assertEqual(used, {"name"})
        self.assertEqual(d._fill_nodes(content, ".odt", {"other": 1}, set()), content)

    def test_stale_results_dropped(self):
        self.assertEqual(d._drop_results('<c r="B3"><f>B2*2</f><v>#VALUE!</v></c><c r="B4"><v>3</v></c>', ".xlsx"),
                         '<c r="B3"><f>B2*2</f></c><c r="B4"><v>3</v></c>')
        ods = ('<table:table-cell table:formula="of:=IF([.B2]>1;1;0)" office:value-type="float" office:value="0" '
               'calcext:value-type="float"><text:p>0</text:p></table:table-cell>'
               '<table:table-cell office:value-type="float" office:value="4"><text:p>4</text:p></table:table-cell>')
        self.assertEqual(d._drop_results(ods, ".ods"),
                         '<table:table-cell table:formula="of:=IF([.B2]>1;1;0)"/>'
                         '<table:table-cell office:value-type="float" office:value="4"><text:p>4</text:p></table:table-cell>')

    def test_empty_shared_strings_keep_their_place(self):
        parts = {"xl/sharedStrings.xml": "<sst><si/><si><t>{{qty}}</t></si></sst>",
                 "xl/worksheets/sheet1.xml": '<c r="A1" t="s"><v>0</v></c><c r="A2" t="s"><v>1</v></c>'}
        d._fill_xlsx_numbers(parts, {"qty": 5}, set())
        self.assertEqual(parts["xl/worksheets/sheet1.xml"], '<c r="A1" t="s"><v>0</v></c><c r="A2"><v>5</v></c>')

    def test_xlsx_numbers_become_numbers(self):
        parts = {"xl/sharedStrings.xml": "<sst><si><t>{{qty}}</t></si><si><t>Name: {{who}}</t></si></sst>",
                 "xl/worksheets/sheet1.xml": '<sheetData><row r="1"><c r="A1" s="2" t="s"><v>0</v></c>'
                                             '<c r="B1" t="s"><v>1</v></c></row></sheetData>'}
        used = set()
        d._fill_xlsx_numbers(parts, {"qty": 3, "who": "Ryan"}, used)
        self.assertIn('<c r="A1" s="2"><v>3</v></c>', parts["xl/worksheets/sheet1.xml"])
        self.assertIn('<c r="B1" t="s"><v>1</v></c>', parts["xl/worksheets/sheet1.xml"])
        self.assertEqual(used, {"qty"})


class Writing(Home):
    def test_text_rows_and_where_it_goes(self):
        out, ask = self.write(path="notes.docx", content=TEXT)
        self.assertIn("Wrote", out)
        self.assertTrue(os.path.isfile(os.path.join(self.home, "office", "notes.docx")))
        self.assertEqual(ask.call_args[0][0], "create")
        out, _ = self.write(path="~/sheets/b.xlsx", rows=[["a", "b"], [1, 2]])
        self.assertIn("2 rows in 1 sheet", out)
        self.assertIn("| 2 | 1 | 2 |", d.read(os.path.join(self.home, "sheets", "b.xlsx")))
        self.assertIn("needs rows", self.write(path="x.xlsx", content="hi")[0])
        self.assertIn("nothing to write", self.write(path="x.docx")[0])
        self.assertIn("use write_file", self.write(path="x.txt", content="hi")[0])
        self.assertIn("Refused", self.write(path="/etc/x.docx", content="hi")[0])

    def test_denied(self):
        with mock.patch.object(files, "_ask", return_value=False):
            out = d._write_document(path="n.docx", content="x")
        self.assertIn("Denied", out)
        self.assertFalse(os.path.exists(os.path.join(self.home, "office", "n.docx")))

    def test_pdf_needs_libreoffice(self):
        with mock.patch.object(d, "soffice", return_value=None):
            self.assertIn("needs LibreOffice", self.write(path="x.pdf", content="hi")[0])

    def test_read_file_reads_office(self):
        path = self.save("docs/q.docx", d.make_docx(TEXT))
        self.assertIn("# Quote for Ryan", files._read_file(path))
        self.save("docs/b.xlsx", d.make_xlsx(d._book([["a"], [1], [2]], None)))
        self.assertIn("A1:A2", files._read_file("~/docs/b.xlsx", part="A1:A2"))


if __name__ == "__main__":
    unittest.main()
