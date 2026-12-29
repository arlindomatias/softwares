"""Types into the private compositor only, as evdev key codes.
Usage: type.py TOKEN... where a token is text:abc, ctrl+z, f8 or wait:0.5"""
import os, sys, time
assert not os.environ["XDG_RUNTIME_DIR"].startswith("/run/"), "live session"
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
CODES = {c: base + i for base, row in ((2, "1234567890-="), (16, "qwertyuiop[]"), (30, "asdfghjkl;'"), (44, "zxcvbnm,./")) for i, c in enumerate(row)}
CODES.update({" ": 57, "ctrl": 29, "shift": 42, "alt": 56, "enter": 28, "esc": 1, "tab": 15, "back": 14, "home": 102, "end": 107, "left": 105, "right": 106, "ro": 89})
CODES.update({"f%d" % n: 58 + n for n in range(1, 11)})
CODES.update({"f11": 87, "f12": 88, "menu": 127})
GAP = float(os.environ.get("GAP", "0.02"))

if os.environ["XDG_CURRENT_DESKTOP"] == "KDE":
    import wl
    c = wl.Client()
    fake = c.bind("org_kde_kwin_fake_input", 4)
    c.send(fake, 0, wl.string("probe") + wl.string("isolated test"))
    c.roundtrip()
    def send(code, down):
        c.send(fake, 10, wl.u(code) + wl.u(int(down)))
        c.roundtrip()
    stop = lambda: None
else:
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    NAME = "org.gnome.Mutter.RemoteDesktop"
    def call(path, iface, method, args=None):
        return bus.call_sync(NAME, path, iface, method, args, None, 0, 5000, None).unpack()
    path, = call("/org/gnome/Mutter/RemoteDesktop", NAME, "CreateSession")
    call(path, NAME + ".Session", "Start")
    time.sleep(0.7)  # keys sent at once can be lost
    def send(code, down):
        call(path, NAME + ".Session", "NotifyKeyboardKeycode", GLib.Variant("(ub)", (code, down)))
    stop = lambda: call(path, NAME + ".Session", "Stop")

def press(names):
    for down, order in ((True, names), (False, names[::-1])):
        for name in order:
            send(CODES[name], down)
            time.sleep(GAP / 2)

press(["shift"])  # GNOME loses the first key of a session
time.sleep(0.3)
for token in sys.argv[1:]:
    if token.startswith("wait:"):
        time.sleep(float(token[5:]))
    elif token.startswith("text:"):
        for ch in token[5:]:
            press(["shift", ch.lower()] if ch.isupper() else [ch])
    else:
        press(token.split("+"))
time.sleep(0.3)
stop()
