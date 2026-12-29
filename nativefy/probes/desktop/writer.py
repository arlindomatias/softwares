"""A stand-in for another editor. Private session only.
Usage: writer.py FILE TEXT  keeps FILE equal to its text.
       writer.py --focus TITLE  activates the window whose title has TITLE."""
import os, sys
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
if sys.argv[1] == "--focus":
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    def call(name, path, iface, method, args):
        return bus.call_sync(name, path, iface, method, args, None, 0, 5000, None).unpack()
    title = sys.argv[2]
    if os.environ["XDG_CURRENT_DESKTOP"] == "KDE":
        runner = ("org.kde.KWin", "/WindowsRunner", "org.kde.krunner1")
        found = [f for f in call(*runner, "Match", GLib.Variant("(s)", (title,)))[0] if title in f[1]]
        call(*runner, "Run", GLib.Variant("(ss)", (found[0][0], "")))
    else:
        js = "global.get_window_actors().map(a => a.meta_window).filter(w => (w.title || '').includes('%s')).forEach(w => Main.activateWindow(w))" % title
        call("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", GLib.Variant("(s)", (js,)))
    sys.exit()
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk
path, start = sys.argv[1:]

def activate(app):
    win = Gtk.ApplicationWindow(application=app, title="other-editor")
    win.set_default_size(500, 300)
    view = Gtk.TextView()
    buffer = view.get_buffer()
    def changed(*_):
        with open(path, "w") as f:
            f.write(buffer.get_property("text"))
    buffer.connect("changed", changed)
    buffer.set_text(start)
    win.set_child(view)
    win.present()
    view.grab_focus()

app = Gtk.Application(application_id="io.nativefy.Writer")
app.connect("activate", activate)
app.run()
