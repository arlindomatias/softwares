"""Shortcut activation, collision and lost session. Only ever run inside iso.sh."""
import os, signal, subprocess, sys, time
from gi.repository import Gio, GLib
import a11y

BUS, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
IFACE = "org.freedesktop.portal.GlobalShortcuts"
OK = "OK" if os.environ["XDG_CURRENT_DESKTOP"] == "KDE" else "Add"

def pump(seconds, done=lambda: False):
    end = time.time() + seconds
    while time.time() < end and not done():
        GLib.MainContext.default().iteration(False)
        time.sleep(0.02)

class App:
    def __init__(self, app_id, tag):
        self.tag = tag
        self.bus = Gio.DBusConnection.new_for_address_sync(
            os.environ["DBUS_SESSION_BUS_ADDRESS"],
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        for iface, name in ((IFACE, "Activated"), ("org.freedesktop.portal.Session", "Closed")):
            self.bus.signal_subscribe(BUS, iface, name, None, None, 0,
                                      lambda *a: print(f"  [{tag}] signal {a[4]}"))
        self.call("org.freedesktop.host.portal.Registry", "Register", "(sa{sv})", (app_id, {}))
        self.session = self.request("c" + tag, "CreateSession", "(a{sv})", ({
            "handle_token": GLib.Variant("s", "c" + tag), "session_handle_token": GLib.Variant("s", tag)},))[1]["session_handle"]

    def call(self, iface, method, sig, args, path=PATH):
        return self.bus.call_sync(BUS, path, iface, method, GLib.Variant(sig, args), None, 0, 8000, None)

    def request(self, token, method, sig, args, click=False):
        out = []
        me = self.bus.get_unique_name()[1:].replace(".", "_")
        self.bus.signal_subscribe(BUS, "org.freedesktop.portal.Request", "Response",
                                  f"{PATH}/request/{me}/{token}", None, 0, lambda *a: out.append(a[5].unpack()))
        self.call(IFACE, method, sig, args)
        pump(5, lambda: out)
        if click and not out:
            print(f"  [{self.tag}] dialog, clicking {OK}:", a11y.click(OK))
            pump(20, lambda: out)
        return out[0] if out else None

    def bind(self):
        t = "b" + self.tag
        r = self.request(t, "BindShortcuts", "(oa(sa{sv})sa{sv})", (self.session, [("analyze", {
            "description": GLib.Variant("s", "Probe analyze"),
            "preferred_trigger": GLib.Variant("s", "CTRL+ALT+a")})], "", {"handle_token": GLib.Variant("s", t)}), True)
        print(f"  [{self.tag}] bind:", r)

def press(label):
    print(label)
    subprocess.run([sys.executable, "inject.py", "key"], check=True)
    pump(3)

def kill(comm_prefix):
    for p in os.listdir("/proc"):
        try:
            env = open(f"/proc/{p}/environ", "rb").read().split(b"\0")
            exe = os.readlink(f"/proc/{p}/exe")
        except OSError:
            continue
        if ("XDG_RUNTIME_DIR=" + os.environ["XDG_RUNTIME_DIR"]).encode() in env and os.path.basename(exe) == comm_prefix:
            print(f"killing own {comm_prefix} pid {p}")
            os.kill(int(p), signal.SIGTERM)

a = App("io.nativefy.Probe", "a")
a.bind()
press("press with A bound")
b = App("io.nativefy.Other", "b")
b.bind()
press("press with A and B holding the same trigger")
if sys.argv[1] == "close":
    a.call("org.freedesktop.portal.Session", "Close", "()", (), a.session)
    press("press after A closed its session")
elif sys.argv[1] == "lost":
    backend = "xdg-desktop-portal-kde" if OK == "OK" else "xdg-desktop-portal-gnome"
    kill(backend); pump(3)
    press("press after backend died")
    kill("xdg-desktop-portal"); pump(3)
    press("press after frontend died")
    try:
        print("ListShortcuts on old session:", a.request("l", "ListShortcuts", "(oa{sv})",
              (a.session, {"handle_token": GLib.Variant("s", "l")})))
    except GLib.Error as e:
        print("ListShortcuts on old session:", e.message)
