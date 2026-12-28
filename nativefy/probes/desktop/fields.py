"""Synthetic text fields with a selected range. Usage: fields.py 3|4. Private session only."""
import os, sys, gi
ver = sys.argv[1]
gi.require_version("Gtk", ver + ".0")
from gi.repository import Gtk, GLib
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
GLib.set_prgname("probe-gtk" + ver)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

def view(text, editable):
    v = Gtk.TextView(editable=editable)
    v.set_size_request(300, 60)
    b = v.get_buffer()
    b.set_text(text)
    b.select_range(b.get_iter_at_offset(6), b.get_iter_at_offset(10))
    return v

entry = Gtk.Entry(text="alpha beta entry")
secret = Gtk.Entry(text="alpha SECRET-9", visibility=False)
widgets = [view("alpha beta view", True), view("alpha beta readonly", False), entry, secret]
for w in widgets:
    box.append(w) if ver == "4" else box.add(w)
if ver == "4":
    win = Gtk.Window(title="probe-fields")
    win.set_child(box)
    win.present()
else:
    win = Gtk.Window(title="probe-fields")
    win.add(box)
    win.show_all()

def select():
    entry.select_region(6, 10)

GLib.timeout_add(1500, select)
loop = GLib.MainLoop()
GLib.timeout_add_seconds(45, loop.quit)
loop.run()
