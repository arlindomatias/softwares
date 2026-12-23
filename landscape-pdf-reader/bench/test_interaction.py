import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import interaction

STUB = [sys.executable, str(Path(__file__).with_name("interaction_stub.py"))]
GOOD = ['{"event":"subtab_switch","ms":12.3}'] * 30 + ['{"event":"frame","ms":16}'] * 300
SELECTION = '{"event":"selection","ms":8.2}'
DONE = '{"event":"done"}'


class Contract(unittest.TestCase):
    def test_good_output(self):
        times = interaction.parse("\n".join([*GOOD, DONE]) + "\n")
        self.assertEqual((len(times["subtab_switch"]), len(times["frame"])), (30, 300))
        self.assertEqual(times["selection"], [])
        times = interaction.parse("\n".join([*GOOD, *[SELECTION] * 30, DONE]))
        self.assertEqual(times["selection"], [8.2] * 30)

    def test_departures(self):
        for lines in ([], GOOD, [DONE], [*GOOD, DONE, DONE], [*GOOD, DONE, GOOD[-1]],
                      [*GOOD[1:], DONE], [GOOD[0], *GOOD, DONE], [*GOOD[:-1], DONE],
                      [*GOOD, "", DONE],
                      [*GOOD, SELECTION, DONE], [*GOOD, *[SELECTION] * 31, DONE],
                      [*GOOD, '{"event":"frame","ms":1', DONE],
                      *([*GOOD, bad, DONE] for bad in (
                          "7", "null", '{"event":"frame"}', '{"event":"frame","ms":"9"}',
                          '{"event":"frame","ms":true}', '{"event":"frame","ms":NaN}',
                          '{"event":"frame","ms":-1}', '{"event":"other","ms":1}',
                          '{"event":"frame","ms":1,"x":2}'))):
            with self.subTest(tail=lines[-2:]), self.assertRaises(interaction.BenchError):
                interaction.parse("\n".join(lines))

    def test_statistics(self):
        times = {"subtab_switch": list(range(1, 31)), "frame": [16.7] * 95 + [16.8] * 5,
                 "selection": [*range(1, 29), 100, 101]}
        summary = interaction.summarize(times)
        switch, frame = summary["subtab_switch"], summary["frame"]
        self.assertEqual((switch["median_ms"], switch["p95_ms"], switch["max_ms"]), (15.5, 29, 30))
        self.assertEqual((frame["share_within_16_7_ms"], frame["p95_ms"], frame["max_ms"]),
                         (0.95, 16.7, 16.8))
        self.assertEqual(summary["selection"], {
            "n": 30, "median_ms": 15.5, "p95_ms": 100, "max_ms": 101,
            "target": "p95 at most 100 ms", "met": True})
        times["selection"][27] = 101
        self.assertFalse(interaction.summarize(times)["selection"]["met"])
        self.assertTrue(switch["met"] and frame["met"])
        self.assertEqual(frame["over_25_ms"], 0)
        times["frame"][0] = 26
        frame = interaction.summarize(times)["frame"]
        self.assertEqual((frame["met"], frame["over_25_ms"]), (False, 1))


class Runs(unittest.TestCase):
    """The stubs open no window, so these runs skip the private display."""

    def bench(self, mode, *options):
        """Return the exit code, the JSON report, the text summary and the warnings."""
        with tempfile.TemporaryDirectory() as folder:
            pdf = Path(folder) / "test.pdf"
            pdf.write_bytes(b"%PDF-1.4")
            warnings = io.StringIO()
            with (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(warnings),
                  mock.patch.object(interaction, "PrivateDisplay") as display):
                private = display.return_value.__enter__.return_value
                private.env = private.wayland_env.return_value = dict(os.environ)
                code = interaction.main(["--pdf", str(pdf), "--out", folder, *options,
                                         "--", *STUB, mode])
                self.assertEqual(display.called, "--real-desktop" not in options)
            return (code, json.loads(next(Path(folder).glob("*.json")).read_text()),
                    next(Path(folder).glob("*.txt")).read_text(), warnings.getvalue())

    def test_good(self):
        code, report, text, warnings = self.bench("good")
        self.assertEqual((code, report["error"], warnings), (0, None, ""))
        self.assertEqual(report["summary"]["subtab_switch"]["max_ms"], 49)
        self.assertEqual(report["summary"]["selection"]["p95_ms"], 33)
        self.assertIn("Selection, 30 samples: median 19.5 ms, p95 33.0 ms, max 34.0 ms", text)
        self.assertIn("not the real desktop", text)
        self.assertIn("cpu", report["environment"])
        self.assertNotIn(str(Path.home()), json.dumps(report))

    def test_slow_reader_misses_every_target(self):
        code, report, text, _ = self.bench("slow", "--display", "wayland")
        self.assertEqual(code, 0)
        self.assertEqual(text.count("MISSED"), 3)
        self.assertAlmostEqual(report["summary"]["frame"]["share_within_16_7_ms"], 0.9)

    def test_older_build_without_selection_lines(self):
        code, report, text, _ = self.bench("old")
        self.assertEqual((code, report["error"], report["summary"]["selection"]), (0, None, None))
        self.assertIn("Selection: NOT MEASURED", text)

    def test_failures(self):
        for mode, message in (("truncated", "no done line"), ("few-switches", "29 subtab_switch"),
                              ("few-frames", "299 frame"),
                              ("few-selections", "29 selection"),
                              ("many-selections", "31 selection"), ("noise", "not JSON"),
                              ("crash", "exit code 3"), ("late-crash", "exit code 4")):
            with self.subTest(mode):
                code, report, text, _ = self.bench(mode)
                self.assertEqual(code, 1)
                self.assertIn(message, report["error"])
                self.assertNotIn("summary", report)
                self.assertIn("FAILED", text)

    def test_timeout(self):
        code, report, _, _ = self.bench("hang", "--timeout", "0.5")
        self.assertEqual((code, report["error"]), (1, "timeout waiting for exit"))

    def test_changed_pdf_fails_the_run(self):
        code, report, text, _ = self.bench("damage")
        self.assertEqual((code, report["error"]), (1, None))
        self.assertIn("THE PDF CHANGED", text)

    def test_real_desktop_warns(self):
        _, report, _, warnings = self.bench("good", "--real-desktop")
        self.assertIn("a window will open", warnings)
        self.assertEqual(report["environment"]["display"], "user session")


if __name__ == "__main__":
    unittest.main()
