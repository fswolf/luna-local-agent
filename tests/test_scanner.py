"""The scanner plugin (plugins/scanner.py): scanimage is a fake, so nothing
is scanned and no network is touched."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from core import turnctx  # noqa: E402
from plugins import scanner  # noqa: E402
from tools import files  # noqa: E402

CANON = "airscan:e0:Canon TR4700 series"
OPTIONS = """All options specific to device `airscan:e0:Canon TR4700 series':
  Standard:
    --resolution 75|100|150|200|300|600dpi [300]
    --mode Color|Gray [Color]
    --source Flatbed|ADF [Flatbed]
"""


try:
    import pypdf  # noqa: F401
    HAVE_PYPDF = True
except ImportError:            # the GitHub run installs no pypdf: only joining a feeder's pages needs it
    HAVE_PYPDF = False


def blank_pdf(path):
    if not HAVE_PYPDF:
        with open(path, "wb") as f:
            f.write(b"%PDF-1.4 a page")
        return
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(width=612, height=792)
    with open(path, "wb") as f:
        w.write(f)


class Sane:
    """scanimage, as it answers with a Canon on the network and a webcam plugged in."""

    def __init__(self):
        self.devices = [("v4l:/dev/video0", "Noname Microsoft LifeCam Studio", "virtual device"),
                        (CANON, "eSCL Canon TR4700 series", "eSCL network scanner")]
        self.options = OPTIONS
        self.feeder_pages = 3
        self.fail = ""
        self.calls = []

    def __call__(self, argv, timeout=60):
        self.calls.append(list(argv))
        if argv[:2] == ["scanimage", "-f"]:
            return 0, "".join(f"{d}\t{l}\t{t}\n" for d, l, t in self.devices)
        if "-A" in argv:
            return 0, self.options
        if self.fail:
            return 1, self.fail
        out = next((a.split("=", 1)[1] for a in argv if a.startswith("--output-file=")), None)
        if out:
            blank_pdf(out) if out.endswith(".pdf") else open(out, "wb").write(b"\x89PNG fake")
            return 0, ""
        batch = next(a.split("=", 1)[1] for a in argv if a.startswith("--batch="))
        for i in range(1, self.feeder_pages + 1):
            blank_pdf(batch % i)
        return 0, f"Scanned page {self.feeder_pages}.\nscanimage: sane_start: Document feeder out of documents\n"


class Scanning(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.sane = Sane()
        self.asked = []
        self.answer = True
        self.conf = {"folder": "~/Documents/Scans", "scanner": ""}
        for p in (mock.patch.object(files, "HOME", self.home),
                  mock.patch.object(scanner, "WINDOWS", False),
                  mock.patch.object(scanner, "_run", self.sane),
                  mock.patch.object(scanner, "settings", lambda: dict(self.conf)),
                  mock.patch("ui.ask_approval", side_effect=lambda **k: self.asked.append(k) or self.answer)):
            p.start()
            self.addCleanup(p.stop)

    def scan(self, name="", feeder=False, **turn):
        with turnctx.begin(**({"source": "typed"} | turn)):
            return scanner._scan_document(name, feeder)

    def scans(self, *parts):
        return os.path.join(self.home, "Documents", "Scans", *parts)

    def test_one_page_from_the_glass(self):
        got = self.scan("receipt.pdf")
        self.assertEqual(got, "Scanned 1 page to ~/Documents/Scans/receipt.pdf.")
        self.assertTrue(os.path.getsize(self.scans("receipt.pdf")) > 0)
        argv = self.sane.calls[-1]
        self.assertEqual(argv[:3], ["scanimage", "-d", CANON])                         # the webcam was skipped
        self.assertIn("--resolution=300", argv)
        self.assertIn("--mode=Color", argv)
        self.assertIn("--source=Flatbed", argv)                                       # the glass, by name
        self.assertEqual(self.asked[0]["title"], "scan to ~/Documents/Scans/receipt.pdf")
        self.assertEqual(self.asked[0]["body"][0], "Put the page on the scanner's glass, then allow.")

    @unittest.skipUnless(HAVE_PYPDF, "needs pypdf")
    def test_the_feeder_into_one_pdf(self):
        got = self.scan("contract", feeder=True)
        self.assertEqual(got, "Scanned 3 pages from the feeder to ~/Documents/Scans/contract.pdf.")
        from pypdf import PdfReader
        self.assertEqual(len(PdfReader(self.scans("contract.pdf")).pages), 3)
        self.assertIn("--source=ADF", self.sane.calls[-1])
        self.assertEqual(self.asked[0]["body"][0], "Put the pages in the feeder, then allow.")

    def test_joining_pages_without_pypdf_says_so(self):
        with mock.patch.dict(sys.modules, {"pypdf": None}), mock.patch.dict(globals(), {"HAVE_PYPDF": False}):
            self.assertEqual(self.scan("x", feeder=True),
                             "Joining the feeder's pages into one PDF needs pypdf: pip install pypdf")

    def test_an_empty_feeder(self):
        self.sane.feeder_pages = 0
        self.assertEqual(self.scan("x", feeder=True), "The feeder is empty: put the pages in and ask again.")

    def test_a_scanner_without_a_feeder(self):
        self.sane.options = OPTIONS.replace("--source Flatbed|ADF [Flatbed]", "--source Flatbed [Flatbed]")
        self.assertIn("has no document feeder", self.scan("x", feeder=True))

    def test_names_pictures_and_never_overwriting(self):
        self.assertIn("~/Documents/Scans/photo.png", self.scan("photo.png"))
        self.assertIn("~/Documents/Scans/receipt.pdf", self.scan("receipt"))
        self.assertIn("~/Documents/Scans/receipt (2).pdf", self.scan("receipt.pdf"))
        if HAVE_PYPDF:
            self.assertIn("~/Documents/Scans/pile.pdf", self.scan("pile.jpg", feeder=True))  # the feeder's pages: one PDF
        self.assertRegex(self.scan(), r"~/Documents/Scans/scan-\d{4}-\d\d-\d\d-\d{6}\.pdf")
        os.makedirs(os.path.join(self.home, "clients"))
        self.assertIn("~/clients/invoice.pdf", self.scan("~/clients/invoice.pdf"))

    def test_the_same_places_as_the_file_tools(self):
        self.assertTrue(self.scan("/etc/x.pdf").startswith("Refused:"))
        self.assertTrue(self.scan("~/.ssh/id_rsa.pdf").startswith("Refused:"))

    def test_no_means_nothing_scanned(self):
        self.answer = False
        self.assertEqual(self.scan("x"), "The user didn't allow that - nothing scanned. Don't retry.")
        self.assertFalse(any(a.startswith("--output-file=") for c in self.sane.calls for a in c))

    def test_no_scanner_and_a_setting_that_names_none(self):
        self.sane.devices = self.sane.devices[:1]                                         # only the webcam
        self.assertEqual(self.scan("x"), "No scanner found. Is it switched on, and on this network or plugged in?")
        self.sane.devices = Sane().devices
        self.conf["scanner"] = "Epson"
        self.assertIn('No scanner called "Epson" (plugins.scanner.scanner). Scanners here: eSCL Canon TR4700 series.',
                      self.scan("x"))

    def test_a_busy_scanner_is_said_and_no_empty_file_is_left(self):
        self.sane.fail = "scanimage: sane_start: Device busy"
        self.assertEqual(self.scan("x.pdf"), "The scanner is busy (another scan or a print?). Try again in a moment.")
        self.assertFalse(os.path.exists(self.scans("x.pdf")))

    def test_a_scheduled_job_scans_without_asking_into_its_own_folders(self):
        jobs = os.path.join(self.home, "jobs")
        with mock.patch.object(files, "job_write_dirs", lambda: [jobs]):
            self.assertIn("Scanned", self.scan("~/jobs/weekly.pdf", source="job:weekly", job="weekly", private=False))
            self.assertIn("can only save scans in its job_write_dirs",
                          self.scan("monthly.pdf", source="job:weekly", job="weekly", private=False))
        self.assertEqual(self.asked, [])

    def test_a_folder_setting_without_a_home_is_under_home(self):
        self.conf["folder"] = "Scans"
        self.assertIn("~/Scans/x.pdf", self.scan("x"))

    def test_a_scan_stopped_part_way_leaves_nothing(self):
        def stuck(argv, timeout=60):
            if "-A" in argv or argv[:2] == ["scanimage", "-f"]:
                return self.sane(argv, timeout)
            out = next(a.split("=", 1)[1] for a in argv if a.startswith("--output-file="))
            open(out, "wb").write(b"half a page")
            raise scanner.subprocess.TimeoutExpired("scanimage", 600)
        with mock.patch.object(scanner, "_run", stuck):
            self.assertEqual(self.scan("x.pdf"), "The scan took longer than 10 minutes and was stopped. Nothing was saved.")
        self.assertFalse(os.path.exists(self.scans("x.pdf")))

    def test_saving_off_means_no_scanning(self):
        with mock.patch.object(files, "_can_write", lambda: False):
            self.assertEqual(self.scan("x"), "Saving files is off (tools pane, Permissions), so scanning is too.")

    def test_discord_asks_its_own_way(self):
        seen = []
        approve = lambda kind, title, body, warn: seen.append(kind) or True  # noqa: E731
        self.assertIn("Scanned", self.scan("x", source="discord", remote="discord", approver=approve))
        self.assertEqual(seen, ["scan"])

    def test_stream_chat_cant_reach_it(self):
        from core import chatroom
        self.assertNotIn("scan_document", chatroom.TOOL_CEILING)

    def test_a_station_asks_on_its_own_screen(self):
        seen = []
        approve = lambda kind, title, body, warn: seen.append((kind, title)) or True  # noqa: E731
        self.assertIn("Scanned", self.scan("x", approver=approve))
        self.assertEqual(seen, [("scan", "scan to ~/Documents/Scans/x.pdf")])

    def test_option_lists_with_spaces_and_ranges(self):
        self.sane.options = ("    --resolution 50..1200dpi [150]\n    --mode Lineart|Gray|Color [Gray]\n"
                             "    --source Flatbed|Automatic Document Feeder|ADF Duplex [Flatbed]\n")
        self.assertEqual(scanner._choices(CANON), ("Automatic Document Feeder", "Flatbed", 300, "Color"))
        self.sane.options = "    --resolution 75|150|600dpi [150]\n"
        self.assertEqual(scanner._choices(CANON), ("", "", 150, ""))

    def test_status_lists_scanners_not_webcams(self):
        with mock.patch.object(scanner.shutil, "which", lambda n: "/usr/bin/" + n):
            text = scanner.status()
        self.assertIn("eSCL Canon TR4700 series  [airscan:e0:Canon TR4700 series]", text)
        self.assertNotIn("LifeCam", text)


class Tool(unittest.TestCase):
    def test_the_words_she_reads(self):
        import tools

        fn = tools._REGISTRY["scan_document"]["spec"]["function"]
        self.assertEqual(fn["description"],
                         "Scan paper on the scanner into a file: a PDF, or a picture if the name ends in .png or .jpg. "
                         "The user puts the paper in and approves in a popup: call it once and report what it says.")


if __name__ == "__main__":
    unittest.main()
