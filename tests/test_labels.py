"""The label plugin (plugins/labels.py): labels drawn, read back with a barcode reader
where one is installed, and sent to a fake network printer on this machine."""
import importlib.util
import os
import re
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from plugins import labels as L  # noqa: E402

PIL = importlib.util.find_spec("PIL") is not None
SEGNO = importlib.util.find_spec("segno") is not None
BROTHER = importlib.util.find_spec("brother_ql") is not None
READER = importlib.util.find_spec("zxingcpp") is not None


def read(img):
    import zxingcpp
    return sorted(r.text for r in zxingcpp.read_barcodes(img.convert("L")))


class Printer:
    """A listening socket that keeps what it's sent, like a label printer's port 9100."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.got = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                data = b""
                while True:
                    part = conn.recv(65536)
                    if not part:
                        break
                    data += part
                self.got.append(data)

    def wait(self, n=1):
        for _ in range(200):
            if len(self.got) >= n:
                return
            threading.Event().wait(0.01)

    def close(self):
        self.sock.close()


def settings(printers, **extra):
    return mock.patch.object(L.config, "plugin_settings", lambda name: {"printers": printers, **extra})


class Barcode(unittest.TestCase):
    def test_the_table(self):
        self.assertEqual(len(L._C128), 107)
        for i, widths in enumerate(L._C128):
            self.assertEqual(sum(map(int, widths)), 13 if i == L.STOP else 11, i)

    def test_the_checksum(self):
        # code B "PJJ123C": 104 + 48*1 + 42*2 + 42*3 + 17*4 + 18*5 + 19*6 + 35*7 = 879, and 879 % 103 = 55
        self.assertEqual(L.code128("PJJ123C")[-13:], [int(w) for w in L._C128[55] + L._C128[L.STOP]])
        self.assertEqual(L.code128("PJJ123C")[:6], [int(w) for w in L._C128[L.START_B]])

    def test_digits_pack_in_pairs(self):
        self.assertEqual(len(L.code128("12345678")), (1 + 4 + 1) * 6 + 7)
        self.assertEqual(len(L.code128("1234567")), (1 + 7 + 1) * 6 + 7)

    def test_only_plain_text(self):
        for bad in ("", "café", "😀"):
            with self.assertRaises(L.Cant):
                L.code128(bad)


class Sizes(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(L._host_port("192.168.0.60"), ("192.168.0.60", 9100))
        self.assertEqual(L._host_port("zebra.local:6101"), ("zebra.local", 6101))
        self.assertEqual(L._host_port("[fe80::1]:9100"), ("fe80::1", 9100))
        self.assertEqual(L._host_port("fe80::1"), ("fe80::1", 9100))

    def test_sizes(self):
        self.assertEqual(L._size("62x29mm"), (62.0, 29.0))
        self.assertEqual([round(x, 3) for x in L._size("4 x 6 in")], [101.6, 152.4])
        self.assertEqual(L._size("2.25x1.25\""), (57.15, 31.75))
        for bad in ("", "62", "0x29mm", "axb"):
            self.assertIsNone(L._size(bad), bad)

    def test_entries(self):
        with settings({"dymo": {"system": "DYMO", "size": "28x89mm"},
                       "bro": {"brother": "192.168.0.50", "model": "QL-820NWB", "label": "62"},
                       "zeb": {"zpl": "192.168.0.60", "size": "2x1in"},
                       "both": {"system": "x", "zpl": "y", "size": "2x1in"},
                       "nosize": {"zpl": "y"}, "nomodel": {"brother": "1.2.3.4", "label": "62"}}):
            s = L.settings()
        self.assertEqual([p["name"] for p in s["printers"]], ["dymo", "bro", "zeb"])
        self.assertEqual(s["printers"][2]["dpi"], 203)
        self.assertEqual(s["printers"][0]["dpi"], 300)
        self.assertEqual(len(s["problems"]), 3)

    def test_picking(self):
        with settings({"zebra one": {"zpl": "a", "size": "2x1in"}, "zebra two": {"zpl": "b", "size": "2x1in"},
                       "dymo": {"system": "D", "size": "28x89mm"}}, printer="dymo"):
            self.assertEqual(L._pick("")["name"], "dymo")
            self.assertEqual(L._pick("zebra one")["name"], "zebra one")
            with self.assertRaises(L.Cant) as e:
                L._pick("zebra")
            self.assertIn("more than one", str(e.exception))
        with settings({}):
            with self.assertRaises(L.Cant):
                L._pick("")


@unittest.skipUnless(PIL, "needs pillow")
class Drawing(unittest.TestCase):
    def setUp(self):
        self.p = settings({})
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_sizes_and_orientation(self):
        self.assertEqual(L.render("Rack 3", width=696, height=271).size, (696, 271))
        self.assertEqual(L.render("Rack 3", width=306, height=991).size, (306, 991))    # runs along the head
        tape = L.render("Kitchen: flour", roll=106, least=150)
        self.assertEqual(tape.size[0], 106)
        self.assertGreater(tape.size[1], 300)                                          # as long as the text needs
        self.assertEqual(L.render("x", roll=106, least=320).size, (106, 320))

    def test_a_label_is_black_and_white_and_has_ink(self):
        img = L.render("Rack 3", width=696, height=271)
        self.assertEqual(img.mode, "1")
        self.assertLess(min(img.getdata()), 1)

    def test_nothing_or_too_much(self):
        for kw, words in ((dict(), "Nothing to print"),
                          (dict(text="\n".join(["A line of words so long that no small label could hold it legibly at all"] * 8)),
                           "won't fit"),
                          (dict(barcode="X" * 60), "too long")):
            with self.assertRaises(L.Cant) as e:
                L.render(width=406, height=203, **kw)
            self.assertIn(words, str(e.exception))

    def test_accents_and_descenders_stay_on_the_label(self):
        from PIL import Image
        for text, kw in (("Ágy Élan", dict(roll=106, least=150)), ("Jumping gypsy\nÉcole ÅÄÖ", dict(width=696, height=271))):
            img = L.render(text, **kw)
            land = img if img.width >= img.height else img.rotate(-90, expand=True)
            left, top, right, bottom = Image.eval(land.convert("L"), lambda v: 255 - v).getbbox()
            self.assertGreater(top, 0, text)
            self.assertLess(bottom, land.height, text)

    def test_more_than_eight_lines_is_said(self):
        with self.assertRaises(L.Cant) as e:
            L.render("\n".join("abcdefghij"), width=696, height=271)
        self.assertIn("8 lines at most; that's 10", str(e.exception))

    @unittest.skipUnless(SEGNO and READER, "needs segno and zxing-cpp")
    def test_they_scan(self):
        cases = [(dict(text="Server room\nRack 3", qr="https://luna.imbored.me", width=696, height=271),
                  ["https://luna.imbored.me"]),
                 (dict(text="Sample 0042", barcode="LAB-0042-A", width=696, height=271), ["LAB-0042-A"]),
                 (dict(qr="ASSET-1234", roll=106, least=150), ["ASSET-1234"]),
                 (dict(text="Ship to\nRyan", qr="TRACK123", barcode="1Z999AA10123456784", width=813, height=1219),
                  ["1Z999AA10123456784", "TRACK123"]),
                 (dict(barcode="INV-2027-0001", width=406, height=203), ["INV-2027-0001"]),
                 (dict(barcode="12345678", text="Toner", roll=696), ["12345678"])]
        for kw, want in cases:
            self.assertEqual(read(L.render(**kw)), want, kw)

    @unittest.skipUnless(SEGNO, "needs segno")
    def test_a_qr_too_big_for_the_label(self):
        with self.assertRaises(L.Cant) as e:
            L.render(qr="x" * 400, roll=106)
        self.assertIn("QR code holds too much", str(e.exception))


def row_bytes(img):
    return (img.width + 7) // 8


@unittest.skipUnless(PIL, "needs pillow")
class Zpl(unittest.TestCase):
    def test_the_graphic_field(self):
        with settings({}):
            img = L.draw_for({"kind": "zpl", "size": (50.8, 25.4), "dpi": 203}, "Bin A-12", "", "")
        data = L.zpl(img, 3).decode()
        self.assertTrue(data.startswith("^XA^PW406^LL203"))
        self.assertTrue(data.endswith("^PQ3,0,1,Y^XZ"))
        total, row, hexed = re.search(r"\^GFA,(\d+),\d+,(\d+),([0-9A-F]+)\^FS", data).groups()
        self.assertEqual((int(total), int(row)), (203 * 51, 51))
        self.assertEqual(len(hexed), 2 * int(total))
        raw = bytes.fromhex(hexed)
        black = sum(1 for y in range(img.height) for x in range(img.width) if img.getpixel((x, y)) == 0)
        self.assertEqual(sum(bin(b).count("1") for b in raw), black)   # a set bit is a black dot, nothing more
        self.assertEqual(raw[:row_bytes(img)], bytes(row_bytes(img)))   # the top margin's row is blank

    def test_sent_to_the_printer(self):
        printer = Printer()
        try:
            with settings({"zebra": {"zpl": f"127.0.0.1:{printer.port}", "size": "2x1in"}}), \
                    mock.patch.object(L, "_ask", lambda *a: True), \
                    mock.patch.object(L.config, "AGENT_DIR", tempfile.mkdtemp()):
                text = L.print_label("Bin A-12", copies=2)
            printer.wait()
            self.assertIn("Sent 2 labels to zebra", text)
            self.assertTrue(printer.got[0].startswith(b"^XA^PW406^LL203"))
            self.assertIn(b"^PQ2,", printer.got[0])
        finally:
            printer.close()

    def test_nothing_listening(self):
        with settings({"zebra": {"zpl": "127.0.0.1:9", "size": "2x1in"}}), \
                mock.patch.object(L, "_ask", lambda *a: True), \
                mock.patch.object(L.config, "AGENT_DIR", tempfile.mkdtemp()):
            self.assertIn("didn't take it", L.print_label("x"))


@unittest.skipUnless(PIL and BROTHER, "needs pillow and brother_ql_next")
class Brother(unittest.TestCase):
    def setUp(self):
        self.p = settings({})
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def brother(self, label, model="QL-820NWB"):
        return {"name": "b", "kind": "brother", "where": "x", "model": model, "label": label, "size": None, "dpi": 300}

    def test_each_kind_of_roll(self):
        for label, model, size in (("62x29", "QL-820NWB", (696, 271)), ("29x90", "QL-820NWB", (306, 991)),
                                   ("d24", "QL-820NWB", (236, 236)), ("62", "QL-820NWB", (696, 348)),
                                   ("102x152", "QL-1100", (1164, 1660))):
            p = self.brother(label, model)
            img = L.draw_for(p, "Rack 3" if label != "d24" else "", "R3" if SEGNO else "", "" if SEGNO else "R3")
            self.assertEqual(img.size, size, label)
            sent = []
            with mock.patch.object(L, "_raw", lambda where, data: sent.append(data)):
                L._brother_send(p, img, 2)
            self.assertIn(b"\x1b@", sent[0][:600], label)                  # initialise
            self.assertTrue(sent[0].endswith(b"\x1a"), label)             # print, and the last one cut

    def test_tape_keeps_to_the_shortest_feed(self):
        self.assertGreaterEqual(L.draw_for(self.brother("12", "QL-1100"), "x", "", "").size[1], 301)

    def test_wrong_model_or_roll(self):
        for p, words in ((self.brother("62", "QL-9999"), "isn't a Brother QL model"),
                         (self.brother("99x99"), "isn't a Brother label name"),
                         (self.brother("102x51", "QL-700"), "doesn't fit a QL-700")):
            with self.assertRaises(L.Cant) as e:
                L.draw_for(p, "x", "", "")
            self.assertIn(words, str(e.exception))


@unittest.skipUnless(PIL, "needs pillow")
class System(unittest.TestCase):
    def test_through_cups(self):
        ran = []
        from plugins import printer as office

        def run(argv, timeout=30):
            ran.append(argv)
            return 0, "request id is DYMO-12 (1 file(s))"
        with settings({"dymo": {"system": "DYMO_LabelWriter_450", "size": "28x89mm"}}), \
                mock.patch.object(office, "printers", lambda: (["DYMO_LabelWriter_450", "HP"], "HP")), \
                mock.patch.object(office, "_run", run), mock.patch.object(L, "WINDOWS", False), \
                mock.patch.object(L, "_ask", lambda *a: True), \
                mock.patch.object(L.config, "AGENT_DIR", tempfile.mkdtemp()):
            self.assertIn("Sent a label to dymo", L.print_label("Ryan\n123 Main St"))
        argv = ran[0]
        self.assertEqual(argv[:6], ["lp", "-d", "DYMO_LabelWriter_450", "-t", "label", "-n"])
        self.assertIn("media=Custom.28x89mm", argv)
        self.assertTrue(argv[-1].endswith("label.pdf"))

    def test_a_printer_the_computer_doesnt_have(self):
        from plugins import printer as office
        with settings({"dymo": {"system": "DYMO", "size": "28x89mm"}}), \
                mock.patch.object(office, "printers", lambda: (["HP"], "HP")), \
                mock.patch.object(L, "_ask", lambda *a: True), \
                mock.patch.object(L.config, "AGENT_DIR", tempfile.mkdtemp()):
            self.assertIn('no printer called "DYMO"', L.print_label("x"))


@unittest.skipUnless(PIL, "needs pillow")
class Tool(unittest.TestCase):
    def test_asked_first_and_a_no_stops_it(self):
        asked = []
        with settings({"zebra": {"zpl": "127.0.0.1:9", "size": "2x1in"}}), \
                mock.patch.object(L, "_ask", lambda *a: asked.append(a) or False), \
                mock.patch.object(L, "send", side_effect=AssertionError("sent")), \
                mock.patch.object(L.config, "AGENT_DIR", tempfile.mkdtemp()):
            self.assertIn("didn't allow", L.print_label("Rack 3", copies=3))
        self.assertEqual(asked[0][1:], ("Rack 3", "", "", 3))

    def test_a_job_doesnt_ask(self):
        from core import turnctx
        sent = []
        with settings({"zebra": {"zpl": "x", "size": "2x1in"}}), \
                mock.patch.object(L, "_ask", side_effect=AssertionError("asked")), \
                mock.patch.object(L, "send", lambda p, img, n: sent.append(n) or ""), \
                mock.patch.object(turnctx, "current", lambda: mock.Mock(job="nightly", approver=None)), \
                mock.patch.object(L.config, "AGENT_DIR", tempfile.mkdtemp()):
            self.assertIn("Sent a label", L.print_label("x"))
        self.assertEqual(sent, [1])

    def test_copies(self):
        for bad in (0, 500, -1, "lots"):
            self.assertIn("Copies must be", L.print_label("x", copies=bad), bad)

    def test_the_words_she_reads(self):
        import tools
        spec = tools._REGISTRY["print_label"]["spec"]["function"]
        self.assertEqual(spec["description"],
                         "Print a label: a few lines of text, a QR code, a barcode, or a mix, drawn to fit the label "
                         "printer's label. The user approves it in a popup: call it once and report what it says.")
        self.assertEqual(set(spec["parameters"]["properties"]), {"text", "qr", "barcode", "copies", "printer"})

    def test_stream_chat_cant_reach_it(self):
        from core import chatroom
        self.assertNotIn("print_label", chatroom.TOOL_CEILING)


if __name__ == "__main__":
    unittest.main()
