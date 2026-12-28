"""GlobalShortcuts portal probe. Only ever run inside iso.sh.
Usage: shortcuts.py APP_ID|- ANSWER  (ANSWER: a button label, 'dump', or 'close')"""
import os, sys, time
from gi.repository import Gio, GLib
import a11y

app_id, answer = sys.argv[1], sys.argv[2]
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
BUS, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
IFACE = "org.freedesktop.portal.GlobalShortcuts"
me = bus.get_unique_name()[1:].replace(".", "_")

def call(iface, method, sig, args, path=PATH):
    return bus.call_sync(BUS, path, iface, method, GLib.Variant(sig, args), None, 0, 10000, None)

def pump(seconds, done=lambda: False):
    end = time.time() + seconds
    while time.time() < end and not done():
        GLib.MainContext.default().iteration(False)
        time.sleep(0.02)

def request(token, send):
    out = []
    path = f"{PATH}/request/{me}/{token}"
    bus.signal_subscribe(BUS, "org.freedesktop.portal.Request", "Response", path, None, 0,
                         lambda *a: out.append(a[5].unpack()))
    try:
        send()
    except GLib.Error as e:
        return ("error", e.message), path, out
    return None, path, out

def signal(*a):
    print("signal", a[4], a[5].unpack())
bus.signal_subscribe(BUS, IFACE, None, None, None, 0, signal)
bus.signal_subscribe(BUS, "org.freedesktop.portal.Session", "Closed", None, None, 0, signal)

if app_id != "-":
    try:
        call("org.freedesktop.host.portal.Registry", "Register", "(sa{sv})", (app_id, {}))
        print("Register ok", app_id)
    except GLib.Error as e:
        print("Register failed:", e.message)

err, _, out = request("c1", lambda: call(IFACE, "CreateSession", "(a{sv})", ({
    "handle_token": GLib.Variant("s", "c1"), "session_handle_token": GLib.Variant("s", "s1")},)))
pump(10, lambda: out)
print("CreateSession:", err or out)
if err or not out or out[0][0] != 0:
    sys.exit()
session = out[0][1]["session_handle"]

shortcuts = [("analyze", {"description": GLib.Variant("s", "Probe analyze"),
                          "preferred_trigger": GLib.Variant("s", "CTRL+ALT+a")})]
err, req, out = request("b1", lambda: call(IFACE, "BindShortcuts", "(oa(sa{sv})sa{sv})",
                        (session, shortcuts, "", {"handle_token": GLib.Variant("s", "b1")})))
pump(6, lambda: out)
print("BindShortcuts early result:", err or out or "pending (dialog expected)")
if not err and not out:
    if answer == "dump":
        a11y.dump()
    elif answer == "close":
        call("org.freedesktop.portal.Request", "Close", "()", (), req)
        print("Request.Close sent")
    else:
        print("clicked", repr(answer), "in", a11y.click(answer))
    pump(20, lambda: out)
    print("BindShortcuts response:", out or "none")
try:
    _, _, listed = request("l1", lambda: call(IFACE, "ListShortcuts", "(oa{sv})",
                           (session, {"handle_token": GLib.Variant("s", "l1")})))
    pump(5, lambda: listed)
    print("ListShortcuts:", listed)
except GLib.Error as e:
    print("ListShortcuts error:", e.message)
