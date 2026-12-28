"""Injects input into the private compositor only.
Usage: inject.py key | move X Y"""
import os, sys, time
assert not os.environ["XDG_RUNTIME_DIR"].startswith("/run/"), "live session"
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
CTRL_ALT_A = (29, 56, 30)

if os.environ["XDG_CURRENT_DESKTOP"] == "KDE":
    import wl
    c = wl.Client()
    fake = c.bind("org_kde_kwin_fake_input", 4)
    c.send(fake, 0, wl.string("probe") + wl.string("isolated test"))
    c.roundtrip()
    if sys.argv[1] == "key":
        for state, keys in ((1, CTRL_ALT_A), (0, CTRL_ALT_A[::-1])):
            for k in keys:
                c.send(fake, 10, wl.u(k) + wl.u(state))
                c.roundtrip()
    else:
        c.send(fake, 9, wl.fixed(float(sys.argv[2])) + wl.fixed(float(sys.argv[3])))
        c.roundtrip()
else:
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    NAME = "org.gnome.Mutter.RemoteDesktop"
    def call(path, iface, method, args=None):
        return bus.call_sync(NAME, path, iface, method, args, None, 0, 5000, None).unpack()
    path, = call("/org/gnome/Mutter/RemoteDesktop", NAME, "CreateSession")
    call(path, NAME + ".Session", "Start")
    time.sleep(0.7)  # keys sent at once can be lost
    if sys.argv[1] == "key":
        for state, keys in ((True, CTRL_ALT_A), (False, CTRL_ALT_A[::-1])):
            for k in keys:
                call(path, NAME + ".Session", "NotifyKeyboardKeycode", GLib.Variant("(ub)", (k, state)))
    else:
        # Relative motion only without a screencast stream. Go to the corner first.
        for dx, dy in ((-5000.0, -5000.0), (float(sys.argv[2]), float(sys.argv[3]))):
            call(path, NAME + ".Session", "NotifyPointerMotionRelative", GLib.Variant("(dd)", (dx, dy)))
    time.sleep(0.5)
    call(path, NAME + ".Session", "Stop")
