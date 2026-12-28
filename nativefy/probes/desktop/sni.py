"""Synthetic StatusNotifierItem. Private session only."""
import os, sys
from gi.repository import Gio, GLib
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
XML = """<node><interface name='org.kde.StatusNotifierItem'>
<property name='Category' type='s' access='read'/><property name='Id' type='s' access='read'/>
<property name='Title' type='s' access='read'/><property name='Status' type='s' access='read'/>
<property name='IconName' type='s' access='read'/><property name='ItemIsMenu' type='b' access='read'/>
<property name='Menu' type='o' access='read'/>
<method name='Activate'><arg type='i' direction='in'/><arg type='i' direction='in'/></method>
</interface></node>"""
PROPS = {"Category": ("s", "ApplicationStatus"), "Id": ("s", "nativefy-probe"), "Title": ("s", "Probe"),
         "Status": ("s", "Active"), "IconName": ("s", "accessories-text-editor"), "ItemIsMenu": ("b", False),
         "Menu": ("o", "/NO_DBUSMENU")}
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
bus.register_object("/StatusNotifierItem", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0],
                    lambda *a: a[-1].return_value(None), lambda *a: GLib.Variant(*PROPS[a[4]]), None)
W = "org.kde.StatusNotifierWatcher"
def register():
    try:
        bus.call_sync(W, "/StatusNotifierWatcher", W, "RegisterStatusNotifierItem",
                      GLib.Variant("(s)", ("/StatusNotifierItem",)), None, 0, 5000, None)
        print("item: registered", flush=True)
    except GLib.Error as e:
        print("item: register failed:", e.message, flush=True)
def owner(*a):
    name, old, new = a[5].unpack()
    print("item: watcher", "appeared" if new else "vanished", flush=True)
    if new:
        register()
bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", None, W, 0, owner)
register()
loop = GLib.MainLoop()
GLib.timeout_add_seconds(40, loop.quit)
loop.run()
