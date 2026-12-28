"""Opens one titled GTK3 window and asks for position 500,300. Private session only."""
import os, sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
GLib.set_prgname(sys.argv[1])
win = Gtk.Window(title=sys.argv[1])
win.set_default_size(200, 100)
win.move(500, 300)
win.show_all()
GLib.timeout_add_seconds(15, Gtk.main_quit)
Gtk.main()
