import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

import first_page

STUB = [sys.executable, str(Path(__file__).with_name("stub.py"))]
PIXEL_TOOLS = ("kwin_wayland", "Xwayland", "dbus-daemon", "pdfinfo")
PDF = b"""%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Count 1/Kids[3 0 R]>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]/Contents 4 0 R>>endobj
4 0 obj<</Length 0>>stream

endstream endobj
trailer<</Size 5/Root 1 0 R>>
%%EOF
"""


class Percentiles(unittest.TestCase):
    def test_nearest_rank(self):
        self.assertEqual(first_page.percentile(range(1, 31), 95), 29)
        self.assertEqual(first_page.percentile(range(1, 101), 95), 95)
        self.assertEqual(first_page.percentile([3, 1, 2], 50), 2)
        self.assertEqual(first_page.percentile([7], 95), 7)

    def test_failures_are_counted(self):
        good = {"ms": 5.0, "error": None, "peak_rss_kib": 0}
        bad = {"ms": None, "error": "timeout", "peak_rss_kib": 0}
        summary = first_page.summarize([good, bad])
        self.assertEqual((summary["n"], summary["failures"], summary["max_ms"]), (2, 1, 5.0))
        self.assertNotIn("median_ms", first_page.summarize([bad]))


class Harness(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.pdf = self.folder / "test.pdf"
        self.pdf.write_bytes(PDF)

    def bench(self, *options, stub=()):
        """Return the exit code and the JSON report."""
        out = self.folder / "out"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = first_page.main(["--pdf", str(self.pdf), "--out", str(out), "--trials", "2",
                                    *options, "--", *STUB, *stub])
        return code, json.loads(next(out.glob("*.json")).read_text())

    def errors(self, *options, stub):
        code, report = self.bench("--cache", "warm", *options, stub=stub)
        self.assertEqual(code, 1)
        self.assertEqual(report["runs"]["warm"]["summary"]["failures"], 2)
        return {t["error"] for t in report["runs"]["warm"]["trials"]}

    def test_known_delay(self):
        code, report = self.bench(stub=["--delay", "0.2"])
        self.assertEqual(code, 0)
        for run in report["runs"].values():
            for trial in run["trials"]:
                self.assertGreaterEqual(trial["ms"], 200)
                self.assertGreater(trial["peak_rss_kib"], 0)

    def test_cold_run_evicts_the_pdf(self):
        _, report = self.bench("--cache", "cold", stub=["--delay", "0"])
        for trial in report["runs"]["cold"]["trials"]:
            self.assertEqual(trial["evicted"][0]["resident_after"], 0)

    def test_timeout(self):
        start = time.monotonic()
        errors = self.errors("--timeout", "0.5", stub=["--mode", "hang"])
        self.assertEqual(errors, {"timeout waiting for first_page event"})
        self.assertLess(time.monotonic() - start, 10)

    def test_exit_code(self):
        self.assertEqual(self.errors(stub=["--mode", "crash"]), {"exit code 3"})

    def test_exit_without_event(self):
        self.assertEqual(self.errors(stub=["--mode", "silent"]), {"exited without first_page event"})

    def test_changed_pdf_fails_the_run(self):
        code, report = self.bench("--cache", "warm", stub=["--mode", "damage", "--delay", "0"])
        self.assertEqual(code, 1)
        self.assertFalse(report["pdf"]["unchanged"])
        self.assertEqual(report["runs"]["warm"]["summary"]["failures"], 0)

    def test_home_folder_is_hidden(self):
        _, report = self.bench("--cache", "warm", "--note", str(Path.home() / "x"),
                               stub=["--delay", "0"])
        self.assertEqual(report["note"], "~/x")
        self.assertNotIn(str(Path.home()), json.dumps(report))

    @unittest.skipUnless(all(map(shutil.which, PIXEL_TOOLS)), "needs " + ", ".join(PIXEL_TOOLS))
    def test_pixels_wait_for_the_page_not_the_window(self):
        log = self.folder / "paint.log"
        command = [*STUB, "--mode", "window", "--delay", "0.5", "--log", str(log)]
        with first_page.PrivateDisplay() as display:
            detector = first_page.PageDetector(display, command, str(self.pdf), 0.9, 15)
            checked = 0
            for _ in range(5):
                trial = detector.trial([*command, str(self.pdf)], display.env, 15)
                self.assertIsNone(trial["error"])
                self.assertGreater(trial["ms"], 500)
                # The stub logs after painting and can be stopped first.
                painted = [int(t) for t in log.read_text().split() if int(t) > trial["start_ns"]]
                if painted:
                    self.assertLess(abs(trial["ms"] - (painted[0] - trial["start_ns"]) / 1e6), 50)
                    checked += 1
            self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
