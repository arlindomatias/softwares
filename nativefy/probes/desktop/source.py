"""Synthetic selection owner. Sets markers on the first key press. Private session only."""
import os, sys, gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"

def activate(app):
    win = Gtk.ApplicationWindow(application=app, title="probe-source")
    win.set_default_size(400, 200)
    win.set_child(Gtk.Label(label="synthetic source"))
    keys = Gtk.EventControllerKey()
    def pressed(*_):
        d = Gdk.Display.get_default()
        d.get_clipboard().set("SYNTH-CLIP")
        d.get_primary_clipboard().set("SYNTH-PRIM")
        print("source: markers set", flush=True)
        return False
    keys.connect("key-pressed", pressed)
    win.add_controller(keys)
    win.present()
    GLib.timeout_add_seconds(60, app.quit)

app = Gtk.Application(application_id="io.nativefy.Source")
app.connect("activate", activate)
app.run()
