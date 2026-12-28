"""Reads both selections through GTK. Usage: reader.py none|window"""
import os, sys, gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
Gtk.init()
loop = GLib.MainLoop()
win = None
if sys.argv[1] == "window":
    win = Gtk.Window(title="probe-reader")
    win.present()
d = Gdk.Display.get_default()

def read():
    if win:
        print(f"reader window focused: {win.is_active()}")
    for name, cb in (("clipboard", d.get_clipboard()), ("primary", d.get_primary_clipboard())):
        def done(c, res, name=name):
            try:
                print(f"{sys.argv[1]} reader {name}: {c.read_text_finish(res)!r}")
            except GLib.Error as e:
                print(f"{sys.argv[1]} reader {name}: error {e.message}")
        cb.read_text_async(None, done)

GLib.timeout_add(2500, read)
GLib.timeout_add(4500, loop.quit)
loop.run()
