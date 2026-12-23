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
from unittest import mock

import first_page
import x11_input

STUB = [sys.executable, str(Path(__file__).with_name("input_stub.py"))]
TOOLS = ("kwin_wayland", "Xwayland", "dbus-daemon")
FIRST, SECOND = "First window", "Second window"


class Refusal(unittest.TestCase):
    """None of these tests may reach a connection, so a call to the libraries fails them."""

    def test_session_displays(self):
        session = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}
        with (mock.patch.dict(os.environ, session),
              mock.patch.object(x11_input, "libraries", side_effect=AssertionError)):
            for env in ({}, {"DISPLAY": ":0"}, {"DISPLAY": ":7", "WAYLAND_DISPLAY": "wayland-0"}):
                with self.subTest(env), self.assertRaises(first_page.BenchError):
                    x11_input.Input(env)


@unittest.skipUnless(all(map(shutil.which, TOOLS)), "needs " + ", ".join(TOOLS))
class PrivateServer(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.log = self.folder / "events"

    def events(self, kind, count):
        """Wait for a number of events of one kind and return them."""
        deadline = time.monotonic() + 5
        while True:
            lines = self.log.read_text().splitlines() if self.log.exists() else []
            found = [e for e in map(json.loads, lines) if e["kind"] == kind]
            if len(found) >= count or time.monotonic() > deadline:
                self.assertEqual(len(found), count, found)
                return found
            time.sleep(0.05)

    def exercise(self, screens, x):
        with x11_input.App([*STUB, str(self.log)], SECOND, screens) as app:
            app.wait(FIRST)
            placed = app.place(SECOND, x, 300, 320, 220)
            self.assertEqual(placed[2:], (x, 300, 320, 220))
            app.focus(SECOND)
            app.type("aBé ł")
            app.key("ctrl+shift+Page_Down")
            keys = [e for e in self.events("key", 9) if not e["name"].endswith("_L")]
            self.assertEqual([e["char"] for e in keys], ["a", "B", "é", " ", "ł", ""])
            self.assertEqual((keys[-1]["name"], keys[-1]["state"] & 5), ("Next", 5))
            self.assertEqual({e["window"] for e in keys}, {SECOND})

            app.click(x + 20, 330, "right")
            app.drag(x + 10, 310, x + 100, 360)
            app.wheel("down", 2)
            press = self.events("press", 4)
            self.assertEqual([(e["window"], e["button"]) for e in press],
                             [(SECOND, 3), (SECOND, 1), (SECOND, 5), (SECOND, 5)])
            self.assertEqual([(e["x"], e["y"]) for e in press[:2]], [(20, 30), (10, 10)])
            release = self.events("release", 4)[1]
            self.assertEqual((release["x"], release["y"]), (100, 60))

            grabbed = []
            with mock.patch.object(x11_input, "write_png",
                                   lambda path, pixels, *size: grabbed.extend([pixels, *size])):
                app.shot("unused")
            wide = grabbed[1] if len(grabbed) > 1 else first_page.WIDTH
            self.assertEqual(wide, first_page.WIDTH * screens)
            offset = (350 * wide + x + 200) * 4
            self.assertEqual(bytes(grabbed[0][offset:offset + 3]), b"\xff\0\0")  # blue
            app.shot(self.folder / "screen.png")
            self.assertGreater((self.folder / "screen.png").stat().st_size, 500)

            app.focus(FIRST)
            app.key("ctrl+q")
            self.assertEqual(app.wait_exit(5), 0)

    def test_one_screen(self):
        self.exercise(1, 700)

    def test_two_screens(self):
        self.exercise(2, 1500)

    def test_copied(self):
        with x11_input.App([*STUB, str(self.log)], FIRST) as app:
            app.focus(FIRST)
            app.key("ctrl+c")
            time.sleep(0.2)
            app.copied()
            with self.assertRaisesRegex(first_page.BenchError, "clipboard has no text"):
                app.copied()

    def test_unmarked_server_is_refused(self):
        with (mock.patch.object(first_page, "PRIVATE_MARK", b"OTHER"),
              first_page.PrivateDisplay() as display):
            with self.assertRaisesRegex(first_page.BenchError, "not a private display"):
                x11_input.Input(display.env)

    def test_script(self):
        script = self.folder / "script"

        def run(text, *command):
            script.write_text(text)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                x11_input.main(["--script", str(script), "--", *command])
            return out.getvalue()

        stub = [*STUB, str(self.log)]
        out = run(f'wait "{SECOND}"\nwindows\norigin "{SECOND}"\nclick 20 30  # comment\n\n'
                  f'focus "{FIRST}"\nkey ctrl+q\nexited 5\n', *stub)
        self.assertIn(f"300x200+500+60 {SECOND}", out)
        event = self.events("press", 1)[0]
        self.assertEqual((event["window"], event["x"], event["y"]), (SECOND, 20, 30))
        for text, command, message in (("jump 1\n", stub, "line 1.*unknown command"),
                                       ("sleep 1\nwindows\n", ["false"], "exited with code 1"),
                                       ("sleep 1\n", ["/no/such/program"], "cannot start")):
            with self.subTest(message), self.assertRaisesRegex(SystemExit, message):
                run(text, *command)


if __name__ == "__main__":
    unittest.main()
