"""Drives the tray item of Nativefy as a panel does. Private session only.
Usage: trayctl.py shown | title | click ID | windows | reopen | shot FILE"""
import os, re, sys, time
from gi.repository import Gio, GLib
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
W = "org.kde.StatusNotifierWatcher"

def call(name, path, iface, method, args=None):
    return bus.call_sync(name, path, iface, method, args, None, 0, 5000, None).unpack()

def get(name, path, iface, prop):
    return call(name, path, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (iface, prop)))[0]

def item():
    for entry in get(W, "/StatusNotifierWatcher", W, "RegisteredStatusNotifierItems"):
        name = re.match(r"[^/@]+", entry).group()
        path = entry[entry.index("/"):] if "/" in entry else "/StatusNotifierItem"
        try:
            if get(name, path, "org.kde.StatusNotifierItem", "Id") == "nativefy":
                return name, path
        except GLib.Error:
            pass
    sys.exit("BAD no tray item")

def click(entry):
    name, path = item()
    menu = get(name, path, "org.kde.StatusNotifierItem", "Menu")
    call(name, menu, "com.canonical.dbusmenu", "Event",
         GLib.Variant("(isvu)", (entry, "clicked", GLib.Variant("i", 0), 0)))

def windows():
    if os.environ["XDG_CURRENT_DESKTOP"] == "KDE":
        found = call("org.kde.KWin", "/WindowsRunner", "org.kde.krunner1", "Match", GLib.Variant("(s)", ("Nativefy",)))[0]
        return len({f[0] for f in found if f[1].endswith("- Nativefy")})
    js = "global.get_window_actors().filter(a => a.meta_window.get_wm_class() === 'nativefy').length"
    return int(call("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", GLib.Variant("(s)", (js,)))[1])

what = sys.argv[1]
if what == "shown":
    name, path = item()
    menu = get(name, path, "org.kde.StatusNotifierItem", "Menu")
    _, (_, _, entries) = call(name, menu, "com.canonical.dbusmenu", "GetLayout", GLib.Variant("(iias)", (0, -1, [])))
    print("tray:", ", ".join(e[1].get("label", "-") for e in entries))
elif what == "title":
    name, path = item()
    print("tray title:", get(name, path, "org.kde.StatusNotifierItem", "Title"))
elif what == "click":
    click(int(sys.argv[2]))
elif what == "windows":
    print(windows())
elif what == "reopen":
    # From the menu entry until the compositor has the window.
    start = time.monotonic()
    click(1)
    while not windows():
        assert time.monotonic() - start < 20, "no window"
        time.sleep(0.005)
    print("%.0f" % ((time.monotonic() - start) * 1000))
elif what == "shot":
    r, w = os.pipe()
    fds = Gio.UnixFDList.new()
    fds.append(w)
    info = bus.call_with_unix_fd_list_sync(
        "org.kde.KWin", "/org/kde/KWin/ScreenShot2", "org.kde.KWin.ScreenShot2", "CaptureWorkspace",
        GLib.Variant("(a{sv}h)", ({}, 0)), None, 0, 9000, fds, None)[0].unpack()[0]
    os.close(w)
    from PIL import Image
    with os.fdopen(r, "rb") as pipe:
        data = pipe.read()
    Image.frombuffer("RGB", (info["width"], info["height"]), data, "raw", "BGRX", info["stride"], 1).save(sys.argv[2])
