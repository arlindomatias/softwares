"""What accessibility offers for the focused text of a real editor. Private session only.
Usage: editors.py read | write OLD NEW"""
import sys, time
from gi.repository import Atspi
import a11y
S = Atspi.StateType

def focused():
    out = []
    for app in a11y.apps():
        if not app:
            continue
        for node, _ in a11y.walk(app):
            states = node.get_state_set()
            if states.contains(S.FOCUSED) and node.get_text_iface():
                out.append((app, node, states))
    return out

def whole(text):
    return Atspi.Text.get_text(text, 0, Atspi.Text.get_character_count(text))

start = time.monotonic()
found = focused()
took = (time.monotonic() - start) * 1000
print(f"  {len(found)} focused text objects, {took:.0f} ms; apps: {[a.get_name() for a in a11y.apps() if a]}")
for app, node, states in found:
    text, edit = node.get_text_iface(), node.get_editable_text_iface()
    n = Atspi.Text.get_n_selections(text)
    r = Atspi.Text.get_selection(text, 0) if n else None
    sel = (r.start_offset, r.end_offset, Atspi.Text.get_text(text, r.start_offset, r.end_offset)) if r else None
    window = node
    while window and window.get_role_name() not in ("frame", "window", "dialog"):
        window = window.get_parent()
    print(f"  {app.get_name()!r} role={node.get_role_name()!r} editable={states.contains(S.EDITABLE)} iface={bool(edit)} "
          f"window_active={bool(window) and window.get_state_set().contains(S.ACTIVE)} chars={Atspi.Text.get_character_count(text)} sel={sel}")
    if sys.argv[1] == "write" and edit and r:
        d = Atspi.EditableText.delete_text(edit, r.start_offset, r.end_offset)
        i = Atspi.EditableText.insert_text(edit, r.start_offset, sys.argv[3], len(sys.argv[3].encode()))
        time.sleep(0.5); node.clear_cache_single()
        print(f"  write: delete={d} insert={i} after={whole(text)!r}")
