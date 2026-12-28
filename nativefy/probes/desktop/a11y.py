"""AT-SPI helpers. Only ever run inside iso.sh."""
import os, time, gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"

def walk(node, depth=0):
    yield node, depth
    for i in range(min(node.get_child_count(), 200)):
        child = node.get_child_at_index(i)
        if child:
            yield from walk(child, depth + 1)

def apps():
    desktop = Atspi.get_desktop(0)
    desktop.clear_cache_single()
    return [desktop.get_child_at_index(i) for i in range(desktop.get_child_count())]

def dump(match=None):
    for app in apps():
        if app and (match is None or match in (app.get_name() or "")):
            for node, depth in walk(app):
                if node.get_name() or node.get_role_name() in ("push button", "button", "text"):
                    print("  " * depth, node.get_role_name(), repr(node.get_name()))

def click(label, app_match=None):
    for app in apps():
        if not app or (app_match and app_match not in (app.get_name() or "")):
            continue
        for node, _ in walk(app):
            if node.get_role_name() in ("push button", "button") and node.get_name() == label:
                action = node.get_action_iface()
                if action and action.get_n_actions():
                    action.do_action(0)
                    return app.get_name()
    return None
