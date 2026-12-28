"""Reads the selected range of each synthetic text object, then tries a targeted replace."""
import sys, time
from gi.repository import Atspi
import a11y

want = sys.argv[1]
found = False
for app in a11y.apps():
    if not app or want not in (app.get_name() or ""):
        continue
    for node, _ in a11y.walk(app):
        text = node.get_text_iface()
        role = node.get_role_name()
        if not text or role in ("label", "static"):
            continue
        n = Atspi.Text.get_character_count(text)
        whole = Atspi.Text.get_text(text, 0, n)
        if "alpha" not in whole and "\u2022" not in whole and "\u25cf" not in whole and role != "password text":
            continue
        found = True
        states = node.get_state_set()
        sel = None
        if Atspi.Text.get_n_selections(text):
            r = Atspi.Text.get_selection(text, 0)
            sel = (r.start_offset, r.end_offset, Atspi.Text.get_text(text, r.start_offset, r.end_offset))
        editable = node.get_editable_text_iface()
        print(f"{role!r} editable_state={states.contains(Atspi.StateType.EDITABLE)} "
              f"iface={bool(editable)} text={whole!r} selection={sel} path_pid={node.get_process_id()}")
        if editable and sel and role != "password text":
            try:
                a = Atspi.EditableText.delete_text(editable, sel[0], sel[1])
                b = Atspi.EditableText.insert_text(editable, sel[0], "BETA", 4)
                time.sleep(0.5)
                node.clear_cache_single()
                after = Atspi.Text.get_text(text, 0, Atspi.Text.get_character_count(text))
                print(f"    write: delete={a} insert={b} after={after!r}")
            except Exception as e:
                print("    write error:", e)
if not found:
    print(f"{want}: no readable synthetic text object; apps seen:",
          [x.get_name() for x in a11y.apps() if x])
