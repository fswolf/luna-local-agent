"""The printer plugin (plugins/printer.py): the print system, LibreOffice and
the browser are all fakes, so nothing prints."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from core import turnctx  # noqa: E402
from plugins import printer  # noqa: E402
from tools import files  # noqa: E402


class Cups:
    """lp and lpstat, as CUPS answers them."""

    def __init__(self, names=("Brother_HL", "Office_Color"), usual="Brother_HL", state=None):
        self.names, self.usual, self.state = list(names), usual, state or {}
        self.calls = []

    def __call__(self, argv, timeout=30):
        self.calls.append(list(argv))
        cmd = os.path.basename(argv[0])
        if argv[:2] == ["lpstat", "-e"]:
            return 0, "".join(n + "\n" for n in self.names)
        if argv[:2] == ["lpstat", "-d"]:
            return (0, f"system default destination: {self.usual}\n") if self.usual else (0, "no system default destination\n")
        if argv[:2] == ["lpstat", "-p"]:
            return 0, self.state.get(argv[2], f"printer {argv[2]} is idle.  enabled since Thu 31 Dec 2026\n")
        if cmd == "lp":
            return 0, f"request id is {argv[2]}-42 (1 file(s))\n"
        if cmd in ("soffice", "chromium"):                     # writes the PDF where it was asked
            if cmd == "soffice":
                out = argv[argv.index("--outdir") + 1]
                pdf = os.path.join(out, os.path.splitext(os.path.basename(argv[-1]))[0] + ".pdf")
            else:
                pdf = next(a for a in argv if a.startswith("--print-to-pdf=")).split("=", 1)[1]
            with open(pdf, "wb") as f:
                f.write(b"%PDF-1.4")
            return 0, ""
        return 1, "unexpected"

    def printed(self):
        return [c for c in self.calls if os.path.basename(c[0]) == "lp"]


class Printing(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.cups = Cups()
        self.asked = []
        self.answer = True
        which = {"lp": "/usr/bin/lp", "lpstat": "/usr/bin/lpstat"}
        self.which = which
        self.p = [mock.patch.object(files, "HOME", self.home),
                  mock.patch.object(printer, "WINDOWS", False),
                  mock.patch.object(printer, "_run", self.cups),
                  mock.patch.object(printer.shutil, "which", lambda n: which.get(n)),
                  mock.patch.object(printer, "settings", lambda: {"printer": ""}),
                  mock.patch("ui.ask_approval", side_effect=lambda **k: self.asked.append(k) or self.answer)]
        for p in self.p:
            p.start()
            self.addCleanup(p.stop)

    def file(self, name, data=b"hello\n"):
        path = os.path.join(self.home, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def print_it(self, path, printer_name="", **turn):
        with turnctx.begin(**({"source": "typed"} | turn)):
            return printer._print_file(path, printer_name)

    def test_a_pdf_on_the_usual_printer_after_a_yes(self):
        got = self.print_it(self.file("report.pdf", b"%PDF-1.4"))
        self.assertEqual(got, "Sent report.pdf to Brother_HL (job Brother_HL-42). It's printing.")
        self.assertEqual(self.cups.printed()[0][:5], ["lp", "-d", "Brother_HL", "-t", "report.pdf"])
        self.assertEqual(self.asked[0]["title"], "print ~/report.pdf")
        self.assertIn("on:      Brother_HL (the usual printer)", self.asked[0]["body"])

    def test_no_means_nothing_printed(self):
        self.answer = False
        self.assertEqual(self.print_it(self.file("a.txt")), "The user didn't allow that - not printed. Don't retry.")
        self.assertEqual(self.cups.printed(), [])

    def test_a_printer_by_name_and_a_wrong_name(self):
        self.assertIn("to Office_Color", self.print_it(self.file("a.txt"), "office_color"))
        self.assertIn("to Office_Color", self.print_it(self.file("a.txt"), "color"))       # part of its name
        self.assertEqual(self.print_it(self.file("a.txt"), "Canon"),
                         'No printer called "Canon". Printers here: Brother_HL (the usual one), Office_Color.')

    def test_a_name_that_fits_two_is_asked_about(self):
        self.cups.names = ["HP_Laser", "HP_Color", "Brother_HL"]
        self.assertEqual(self.print_it(self.file("a.txt"), "hp"),
                         '"hp" could be more than one printer: HP_Laser, HP_Color. Say which.')
        self.assertEqual(self.cups.printed(), [])

    def test_a_setting_that_names_no_printer_says_so(self):
        with mock.patch.object(printer, "settings", lambda: {"printer": "Gone"}):
            self.assertIn('No printer called "Gone" (plugins.printer.printer).', self.print_it(self.file("a.txt")))

    def test_cups_not_running_isnt_no_printers(self):
        cups = self.cups

        def stopped(argv, timeout=30):
            return (1, "lpstat: Bad file descriptor\n") if argv[:2] == ["lpstat", "-e"] else cups(argv, timeout)
        with mock.patch.object(printer, "_run", stopped):
            self.assertEqual(self.print_it(self.file("a.txt")),
                             "The print system (CUPS) isn't answering: lpstat: Bad file descriptor.")

    def test_text_that_isnt_utf8_still_prints(self):
        self.assertIn("Sent old", self.print_it(self.file("old", "caf\xe9 cr\xe8me\n".encode("latin-1"))))

    def test_no_printers(self):
        self.cups.names = []
        self.assertEqual(self.print_it(self.file("a.txt")), "No printers are set up on this computer.")

    def test_a_stopped_printer_is_said(self):
        self.cups.state["Brother_HL"] = "printer Brother_HL disabled since Thu 31 Dec 2026 -\n\tMedia Empty\n"
        self.assertEqual(self.print_it(self.file("a.txt")),
                         "Sent a.txt to Brother_HL (job Brother_HL-42), but the printer says: Media Empty. "
                         "It won't come out until that's fixed.")

    def test_word_files_go_through_libreoffice(self):
        self.which["soffice"] = "/usr/bin/soffice"
        got = self.print_it(self.file("letter.docx", b"PK\x03\x04"))
        self.assertIn("Sent letter.docx", got)
        self.assertTrue(self.cups.printed()[0][-1].endswith("letter.pdf"))                 # the converted one
        self.assertIn("first:   made into a PDF by LibreOffice", self.asked[0]["body"])
        del self.which["soffice"]
        self.assertEqual(self.print_it(self.file("letter.docx", b"PK\x03\x04")),
                         "Can't print .docx files here: they need LibreOffice, which isn't installed.")

    def test_web_pages_by_a_browser(self):
        self.which["chromium"] = "/usr/bin/chromium"
        self.assertIn("Sent page.html", self.print_it(self.file("page.html", b"<p>hi</p>")))
        self.assertTrue(self.cups.printed()[0][-1].endswith("page.pdf"))
        browser = next(c for c in self.cups.calls if c[0] == "/usr/bin/chromium")
        self.assertTrue(any(x.startswith("--user-data-dir=") for x in browser))      # not the open browser's
        del self.which["chromium"]
        with mock.patch.object(printer.os.path, "exists", lambda p: False):
            self.assertEqual(self.print_it(self.file("page.html", b"<p>hi</p>")),
                             "Can't print web pages here: that needs Chrome, Chromium, Edge or LibreOffice.")

    def test_text_of_any_name_and_a_type_nothing_prints(self):
        self.assertIn("Sent notes", self.print_it(self.file("notes", b"plain words\n")))
        self.assertEqual(self.print_it(self.file("plan.dwg", b"\0\x01AC1032")),
                         "Can't print .dwg files here: no program on this computer can print them.")

    def test_a_scheduled_job_prints_without_asking(self):
        got = self.print_it(self.file("timetable.pdf", b"%PDF"), source="job:monthly", job="monthly", private=False)
        self.assertIn("Sent timetable.pdf", got)
        self.assertEqual(self.asked, [])

    def test_discord_asks_its_own_way(self):
        seen = []
        approve = lambda kind, title, body, warn: seen.append(kind) or False  # noqa: E731
        got = self.print_it(self.file("a.txt"), source="discord", remote="discord", approver=approve)
        self.assertEqual((seen, got), (["print"], "The user didn't allow that - not printed. Don't retry."))
        self.assertEqual(self.asked, [])
        approve = lambda kind, title, body, warn: True  # noqa: E731
        self.assertIn("Sent a.txt", self.print_it(self.file("a.txt"), source="discord", remote="discord", approver=approve))

    def test_stream_chat_cant_reach_it(self):
        from core import chatroom
        self.assertNotIn("print_file", chatroom.TOOL_CEILING)

    def test_a_station_asks_on_its_own_screen(self):
        seen = []
        approve = lambda kind, title, body, warn: seen.append((kind, title)) or True  # noqa: E731
        self.assertIn("Sent", self.print_it(self.file("a.txt"), approver=approve))
        self.assertEqual(seen, [("print", "print ~/a.txt")])
        self.assertEqual(self.asked, [])

    def test_the_same_paths_as_reading(self):
        self.assertTrue(self.print_it("/etc/passwd").startswith("Refused:"))
        os.makedirs(os.path.join(self.home, ".ssh"))
        self.assertTrue(self.print_it(self.file(".ssh/id_rsa")).startswith("Refused:"))
        self.assertEqual(self.print_it(os.path.join(self.home, "nope.pdf")), "~/nope.pdf doesn't exist")

    def test_reading_off_means_no_printing(self):
        with mock.patch.object(files, "_can_read", lambda: False):
            self.assertEqual(self.print_it(self.file("a.txt")),
                             "Reading files is off (tools pane, Permissions), so printing is too.")

    def test_status_lists_the_printers(self):
        with mock.patch.object(printer, "settings", lambda: {"printer": "Office_Color"}):
            text = printer.status()
        self.assertIn("  Brother_HL  (the usual one)", text)
        self.assertIn("  Office_Color  (set in plugins.printer.printer)", text)

    def test_the_setting_picks_the_printer(self):
        with mock.patch.object(printer, "settings", lambda: {"printer": "Office_Color"}):
            self.assertIn("to Office_Color", self.print_it(self.file("a.txt")))


class Windows(unittest.TestCase):
    def test_how_each_type_prints(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        with mock.patch.object(printer, "WINDOWS", True):
            for name, data, how in (("a.pdf", b"%PDF", "draw"), ("a.png", b"\x89PNG", "draw"),
                                    ("a.txt", b"hi", "notepad"), ("notes", b"hi", "notepad"),
                                    ("a.docx", b"PK", "shell"), ("a.html", b"<p>", "web"),
                                    ("plan.dwg", b"\0\x01", "shell")):
                path = os.path.join(home, name)
                with open(path, "wb") as f:
                    f.write(data)
                self.assertEqual(printer.plan(path), how, name)


class Tool(unittest.TestCase):
    def test_the_words_she_reads(self):
        import tools

        fn = tools._REGISTRY["print_file"]["spec"]["function"]
        self.assertEqual(fn["description"],
                         "Print a whole file on a printer. If you only know the file's name, find it first with "
                         "search_files. The user approves each print in a popup: call it once and report what it says.")
        self.assertEqual(fn["parameters"]["properties"]["printer"]["description"],
                         "Optional: a printer's name. Leave it empty for the usual printer.")

    def test_scheduled_jobs_have_it(self):
        from plugins import cron

        self.assertIn("print_file", cron.DEFAULT_TOOLS)


if __name__ == "__main__":
    unittest.main()
