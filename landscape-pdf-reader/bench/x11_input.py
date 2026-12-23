#!/usr/bin/env python3
"""Run a program on a private X server and send it real pointer and key events.

python3 bench/x11_input.py [--screens 2] [--script FILE] -- command ...

The script comes from FILE or stdin, one command per line. See README.md.
"""
import argparse
import contextlib
import ctypes
import os
import shlex
import subprocess
import sys
import time
from ctypes import POINTER, byref, c_char_p, c_int, c_long, c_uint, c_ulong, c_void_p
from typing import NamedTuple

from first_page import PRIVATE_MARK, BenchError, PrivateDisplay, stop, write_png

BUTTONS = {"left": 1, "middle": 2, "right": 3}
WHEEL = {"up": 4, "down": 5, "left": 6, "right": 7}
TAKE_CLIPBOARD = """
import sys, tkinter
root = tkinter.Tk()
root.withdraw()
try:
    text = root.clipboard_get()
except tkinter.TclError:
    text = ""
root.clipboard_clear()
root.update()
sys.exit(0 if text.strip() else 3)
"""
MODIFIERS = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "super": "Super_L"}
PAUSE = 0.02  # seconds between events, so that programs see them one by one


class Window(NamedTuple):
    id: int
    title: str
    x: int
    y: int
    width: int
    height: int


class Attributes(ctypes.Structure):
    _fields_ = [(n, c_int) for n in ("x", "y", "width", "height", "border_width", "depth")] + [
        ("visual", c_void_p), ("root", c_ulong), ("c_class", c_int), ("bit_gravity", c_int),
        ("win_gravity", c_int), ("backing_store", c_int), ("backing_planes", c_ulong),
        ("backing_pixel", c_ulong), ("save_under", c_int), ("colormap", c_ulong),
        ("map_installed", c_int), ("map_state", c_int), ("all_event_masks", c_long),
        ("your_event_mask", c_long), ("do_not_propagate_mask", c_long),
        ("override_redirect", c_int), ("screen", c_void_p)]


class ClientMessage(ctypes.Structure):
    _fields_ = [("type", c_int), ("serial", c_ulong), ("send_event", c_int), ("display", c_void_p),
                ("window", c_ulong), ("message_type", c_ulong), ("format", c_int),
                ("data", c_long * 5), ("pad", c_long * 24)]


class ErrorEvent(ctypes.Structure):
    _fields_ = [("type", c_int), ("display", c_void_p), ("resource", c_ulong), ("serial", c_ulong),
                ("error_code", ctypes.c_ubyte), ("request_code", ctypes.c_ubyte),
                ("minor_code", ctypes.c_ubyte)]


errors = []


@ctypes.CFUNCTYPE(c_int, c_void_p, POINTER(ErrorEvent))
def on_error(_, event):
    # The default handler of Xlib ends the process, for example when a window closes.
    errors.append(event.contents.error_code)
    return 0


def libraries():
    x11, xtst = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
    for library, name, result, *arguments in (
            (x11, "XOpenDisplay", c_void_p, c_char_p),
            (x11, "XCloseDisplay", c_int, c_void_p),
            (x11, "XDefaultRootWindow", c_ulong, c_void_p),
            (x11, "XInternAtom", c_ulong, c_void_p, c_char_p, c_int),
            (x11, "XSync", c_int, c_void_p, c_int),
            (x11, "XFree", c_int, c_void_p),
            (x11, "XSetErrorHandler", c_void_p, c_void_p),
            (x11, "XGetWindowProperty", c_int, c_void_p, c_ulong, c_ulong, c_long, c_long, c_int,
             c_ulong, POINTER(c_ulong), POINTER(c_int), POINTER(c_ulong), POINTER(c_ulong),
             POINTER(c_void_p)),
            (x11, "XQueryTree", c_int, c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong),
             POINTER(POINTER(c_ulong)), POINTER(c_uint)),
            (x11, "XGetWindowAttributes", c_int, c_void_p, c_ulong, POINTER(Attributes)),
            (x11, "XMoveResizeWindow", c_int, c_void_p, c_ulong, c_int, c_int, c_uint, c_uint),
            (x11, "XRaiseWindow", c_int, c_void_p, c_ulong),
            (x11, "XSetInputFocus", c_int, c_void_p, c_ulong, c_int, c_ulong),
            (x11, "XGetInputFocus", c_int, c_void_p, POINTER(c_ulong), POINTER(c_int)),
            (x11, "XSendEvent", c_int, c_void_p, c_ulong, c_int, c_long, c_void_p),
            (x11, "XStringToKeysym", c_ulong, c_char_p),
            (x11, "XDisplayKeycodes", c_int, c_void_p, POINTER(c_int), POINTER(c_int)),
            (x11, "XGetKeyboardMapping", POINTER(c_ulong), c_void_p, ctypes.c_ubyte, c_int,
             POINTER(c_int)),
            (x11, "XChangeKeyboardMapping", c_int, c_void_p, c_int, c_int, POINTER(c_ulong), c_int),
            (xtst, "XTestQueryExtension", c_int, c_void_p, *[POINTER(c_int)] * 4),
            (xtst, "XTestFakeMotionEvent", c_int, c_void_p, c_int, c_int, c_int, c_ulong),
            (xtst, "XTestFakeButtonEvent", c_int, c_void_p, c_uint, c_int, c_ulong),
            (xtst, "XTestFakeKeyEvent", c_int, c_void_p, c_uint, c_int, c_ulong)):
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
    return x11, xtst


def refuse_session(env):
    """Stop unless env names displays other than the ones of the user's session."""
    if not env.get("DISPLAY"):
        raise BenchError("no private X server in this environment")
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        if env.get(name) and env[name] == os.environ.get(name):
            raise BenchError(f"refused: {name}={env[name]} is the user session")


class Input:
    """Input and window control for one private X server. It refuses any other server."""

    def __init__(self, env):
        refuse_session(env)
        self.x11, self.xtst = libraries()
        self.display = self.x11.XOpenDisplay(env["DISPLAY"].encode())
        if not self.display:
            raise BenchError("cannot connect to the private X server")
        self.root = self.x11.XDefaultRootWindow(self.display)
        if not self.property(self.root, PRIVATE_MARK):
            self.close()
            raise BenchError(f"refused: {env['DISPLAY']} is not a private display of this harness")
        self.x11.XSetErrorHandler(on_error)
        if not self.xtst.XTestQueryExtension(self.display, *[byref(c_int()) for _ in range(4)]):
            self.close()
            raise BenchError("the private X server has no XTEST")
        self.managed = bool(self.property(self.root, b"_NET_SUPPORTING_WM_CHECK"))

    def close(self):
        self.x11.XCloseDisplay(self.display)

    def sync(self):
        self.x11.XSync(self.display, 0)
        time.sleep(PAUSE)

    def atom(self, name):
        return self.x11.XInternAtom(self.display, name, 0)

    def property(self, window, name):
        """Return the bytes of a window property. Empty when it is missing."""
        kind, form, count, left, data = c_ulong(), c_int(), c_ulong(), c_ulong(), c_void_p()
        status = self.x11.XGetWindowProperty(
            self.display, window, self.atom(name), 0, 1024, 0, 0, byref(kind), byref(form),
            byref(count), byref(left), byref(data))
        if status or not data:
            return b""
        size = {8: 1, 16: 2, 32: ctypes.sizeof(c_long)}.get(form.value, 0)
        value = ctypes.string_at(data, count.value * size)
        self.x11.XFree(data)
        return value

    # Windows

    def windows(self):
        """Return the visible titled top-level windows, the topmost one last."""
        found = []
        parent, children, count = c_ulong(), POINTER(c_ulong)(), c_uint()
        self.x11.XSync(self.display, 0)
        self.x11.XQueryTree(self.display, self.root, byref(c_ulong()), byref(parent),
                            byref(children), byref(count))
        ids = children[:count.value]
        if children:
            self.x11.XFree(children)
        for window in ids:
            attributes = Attributes()
            if not self.x11.XGetWindowAttributes(self.display, window, byref(attributes)):
                continue
            title = self.property(window, b"_NET_WM_NAME") or self.property(window, b"WM_NAME")
            if attributes.map_state == 2 and title and attributes.width > 1:
                found.append(Window(window, title.decode(errors="replace"), attributes.x,
                                    attributes.y, attributes.width, attributes.height))
        return found

    def window(self, title):
        """Return the window with this title, or else the only one that contains it."""
        windows = self.windows()
        matches = ([w for w in windows if w.title == title]
                   or [w for w in windows if title in w.title])
        if len(matches) != 1:
            titles = ", ".join(repr(w.title) for w in windows) or "none"
            raise BenchError(f"{len(matches)} windows match {title!r}. Open windows: {titles}")
        return matches[0]

    def focus(self, title):
        """Raise a window and give it the keyboard."""
        window = self.window(title)
        if self.managed:
            self.ask_manager(window, b"_NET_ACTIVE_WINDOW", 2)
        else:
            self.x11.XRaiseWindow(self.display, window.id)
            self.x11.XSetInputFocus(self.display, window.id, 2, 0)
        focused = c_ulong()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            self.sync()
            self.x11.XGetInputFocus(self.display, byref(focused), byref(c_int()))
            if self.contains(window.id, focused.value):
                return
        raise BenchError(f"{title!r} did not get the keyboard focus")

    def ask_manager(self, window, request, *data):
        message = ClientMessage(type=33, window=window.id, format=32,
                                message_type=self.atom(request))
        message.data[:len(data)] = data
        self.x11.XSendEvent(self.display, self.root, 0, 0x180000, byref(message))

    def contains(self, window, inner):
        """Report whether inner is the window or one of its descendants."""
        while inner > 1:
            if inner == window:
                return True
            parent, children = c_ulong(), POINTER(c_ulong)()
            if not self.x11.XQueryTree(self.display, inner, byref(c_ulong()), byref(parent),
                                       byref(children), byref(c_uint())):
                return False
            if children:
                self.x11.XFree(children)
            inner = parent.value
        return False

    def place(self, title, x, y, width=None, height=None):
        """Move a window and optionally resize it. Return its real geometry.

        The position is that of the content. A title bar lies above it.
        """
        window = self.window(title)
        width, height = width or window.width, height or window.height
        if self.managed:
            # KWin maximizes tall windows and then ignores their size.
            self.ask_manager(window, b"_NET_WM_STATE", 0,
                             self.atom(b"_NET_WM_STATE_MAXIMIZED_VERT"),
                             self.atom(b"_NET_WM_STATE_MAXIMIZED_HORZ"), 2)
            # Static gravity, all four values set, sent on behalf of the user.
            self.ask_manager(window, b"_NET_MOVERESIZE_WINDOW", 10 | 0xF << 8 | 2 << 12,
                             x, y, width, height)
        else:
            self.x11.XMoveResizeWindow(self.display, window.id, x, y, width, height)
        self.sync()
        time.sleep(0.2)
        return self.window(title)

    # Pointer. Coordinates belong to the whole X screen.

    def move(self, x, y):
        self.xtst.XTestFakeMotionEvent(self.display, -1, round(x), round(y), 0)
        self.sync()

    def button(self, number, down):
        self.xtst.XTestFakeButtonEvent(self.display, number, down, 0)
        self.sync()

    def click(self, x, y, button="left"):
        self.move(x, y)
        self.button(BUTTONS[button], 1)
        self.button(BUTTONS[button], 0)

    def drag(self, x1, y1, x2, y2, button="left", steps=10):
        self.move(x1, y1)
        self.button(BUTTONS[button], 1)
        for step in range(1, steps + 1):
            self.move(x1 + (x2 - x1) * step / steps, y1 + (y2 - y1) * step / steps)
        self.button(BUTTONS[button], 0)

    def wheel(self, direction, clicks=1):
        for _ in range(clicks):
            self.button(WHEEL[direction], 1)
            self.button(WHEEL[direction], 0)

    # Keyboard. Keys go to the window that has the focus.

    def keycode(self, keysym):
        """Return the keycode of a keysym and whether it needs Shift."""
        low, high, per_key = c_int(), c_int(), c_int()
        self.x11.XDisplayKeycodes(self.display, byref(low), byref(high))
        count = high.value - low.value + 1
        table = self.x11.XGetKeyboardMapping(self.display, low.value, count, byref(per_key))
        size = per_key.value
        rows = [table[i * size:(i + 1) * size] for i in range(count)]
        self.x11.XFree(table)
        for shift in (0, 1):
            for i, row in enumerate(rows):
                if row[shift] == keysym:
                    return low.value + i, shift
        # The layout lacks this key, so give it to an unused keycode.
        spare = max((low.value + i for i, row in enumerate(rows) if not any(row)), default=None)
        if spare is None:
            raise BenchError("no unused keycode is left")
        self.x11.XChangeKeyboardMapping(self.display, spare, 2, (c_ulong * 2)(keysym, keysym), 1)
        self.sync()
        time.sleep(0.2)
        return spare, 0

    def press(self, keysym, modifiers=()):
        code, shift = self.keycode(keysym)
        held = [self.keycode(self.keysym(MODIFIERS[m]))[0]
                for m in dict.fromkeys([*modifiers, *["shift"] * shift])]
        for key in [*held, code]:
            self.xtst.XTestFakeKeyEvent(self.display, key, 1, 0)
            self.sync()
        for key in [code, *reversed(held)]:
            self.xtst.XTestFakeKeyEvent(self.display, key, 0, 0)
            self.sync()

    def keysym(self, name):
        keysym = self.x11.XStringToKeysym(name.encode())
        if not keysym:
            raise BenchError(f"unknown key name: {name}")
        return keysym

    def key(self, combination):
        """Press a key by its keysym name, for example ctrl+shift+Tab or Page_Down."""
        *modifiers, name = combination.split("+")
        unknown = set(modifiers) - set(MODIFIERS)
        if unknown:
            raise BenchError(f"unknown modifier: {', '.join(sorted(unknown))}")
        self.press(self.keysym(name), modifiers)

    def type(self, text):
        for char in text:
            code = ord(char)
            latin = 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF
            self.press(self.keysym("Return") if char == "\n"
                       else code if latin else 0x1000000 | code)


class App(Input):
    """Start a private display and a program on it. Stop both at the end."""

    def __init__(self, command, window=None, screens=1, timeout=20, env=None, quiet=False):
        self.quiet = quiet
        self.command, self.first, self.timeout = command, window, timeout
        self.private = PrivateDisplay(screens)
        self.extra = env or {}

    def __enter__(self):
        with contextlib.ExitStack() as cleanup:
            cleanup.enter_context(self.private)
            env = self.private.env | self.extra
            refuse_session(env)
            super().__init__(env)
            cleanup.callback(self.close)
            output = subprocess.DEVNULL if self.quiet else None
            try:
                self.process = subprocess.Popen(self.command, env=env, stdin=subprocess.DEVNULL,
                                                stdout=output, stderr=output,
                                                start_new_session=True)
            except OSError as error:
                raise BenchError(f"cannot start the program: {error.strerror}") from None
            cleanup.callback(stop, self.process)
            if self.first:
                self.wait(self.first, self.timeout)
            self.cleanup = cleanup.pop_all()
        return self

    def __exit__(self, *error):
        return self.cleanup.__exit__(*error)

    def check(self):
        if self.process.poll() is not None:
            raise BenchError(f"the program exited with code {self.process.returncode}")

    def wait(self, title, timeout=20):
        """Wait until a window with this title is visible."""
        deadline = time.monotonic() + timeout
        while True:
            self.check()
            try:
                return self.window(title)
            except BenchError:
                if time.monotonic() > deadline:
                    raise
            time.sleep(0.05)

    def wait_exit(self, timeout=20):
        """Wait until the program ends and return its exit code."""
        try:
            return self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            raise BenchError("the program did not exit") from None

    def copied(self):
        """Expect text on the clipboard, then empty it. The text is never shown."""
        code = subprocess.run([sys.executable, "-c", TAKE_CLIPBOARD], env=self.private.env,
                              stderr=subprocess.DEVNULL, timeout=20).returncode
        if code:
            raise BenchError("the clipboard has no text" if code == 3
                             else "cannot read the clipboard, is tkinter installed?")

    def shot(self, path):
        """Save the whole private screen as PNG, all monitors side by side."""
        self.sync()
        display = self.private
        if not self.managed:
            write_png(path, display.grab())
            return
        # A managed server has an empty root window, so stack the windows here.
        wide, high = display.width, display.height
        canvas = bytearray(wide * high * 4)
        for w in self.windows():
            pixels = display.grab((0, 0, w.width, w.height), w.id)
            left, right = max(0, w.x), min(wide, w.x + w.width)
            for y in range(max(0, w.y), min(high, w.y + w.height)):
                if left < right:
                    start = ((y - w.y) * w.width + left - w.x) * 4
                    canvas[(y * wide + left) * 4:(y * wide + right) * 4] = (
                        pixels[start:start + (right - left) * 4])
        write_png(path, canvas, wide, high)


# Script

def point(app, origin, x, y):
    base = app.window(origin) if origin else None
    return int(x) + (base.x if base else 0), int(y) + (base.y if base else 0)


def run_script(app, lines):
    origin = None
    for number, line in enumerate(lines, 1):
        try:
            words = shlex.split(line, comments=True)
            if not words:
                continue
            name, *args = words
            if name == "exited":
                code = app.wait_exit(*map(float, args))
                if code:
                    raise BenchError(f"the program exited with code {code}")
                return
            app.check()
            if name == "wait":
                app.wait(args[0], *map(float, args[1:]))
            elif name == "windows":
                for w in app.windows():
                    print(f"{w.width}x{w.height}+{w.x}+{w.y} {w.title}", flush=True)
            elif name == "origin":
                origin = args[0] if args else None
                if origin:
                    app.window(origin)
            elif name == "focus":
                app.focus(*args)
            elif name == "place":
                app.place(args[0], *map(int, args[1:]))
            elif name == "move":
                app.move(*point(app, origin, *args))
            elif name == "click":
                app.click(*point(app, origin, *args[:2]), *args[2:])
            elif name == "drag":
                app.drag(*point(app, origin, *args[:2]), *point(app, origin, *args[2:]))
            elif name == "wheel":
                app.wheel(args[0], *map(int, args[1:]))
            elif name == "key":
                app.key(*args)
            elif name == "type":
                app.type(*args)
            elif name == "sleep":
                time.sleep(float(*args))
            elif name == "copied":
                app.copied(*args)
            elif name == "shot":
                app.shot(*args)
            else:
                raise BenchError(f"unknown command: {name}")
        except (BenchError, ValueError, TypeError, IndexError, KeyError) as error:
            raise BenchError(f"line {number}, {line.strip()!r}: {error}") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--screens", type=int, choices=(1, 2), default=1)
    parser.add_argument("--script", metavar="FILE", help="read commands from here, not from stdin")
    parser.add_argument("command", nargs="+")
    args = parser.parse_args(argv)
    try:
        with (open(args.script) if args.script else contextlib.nullcontext(sys.stdin)) as lines:
            with App(args.command, screens=args.screens) as app:
                run_script(app, lines)
    except (BenchError, OSError) as error:
        sys.exit(f"error: {error}")


if __name__ == "__main__":
    main()
