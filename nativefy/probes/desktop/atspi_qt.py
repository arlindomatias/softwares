"""Makes a synthetic selection through AT-SPI, then replaces it and reports focus."""
import sys, time
from gi.repository import Atspi
import a11y
for app in a11y.apps():
    if not app or sys.argv[1] not in (app.get_name() or ""):
        continue
    for node, _ in a11y.walk(app):
        text = node.get_text_iface()
        if not text or node.get_role_name() != "text":
            continue
        read = lambda: Atspi.Text.get_text(text, 0, Atspi.Text.get_character_count(text))
        if "alpha" not in read():
            continue
        print("field focused:", node.get_state_set().contains(Atspi.StateType.FOCUSED))
        if not Atspi.Text.get_n_selections(text):
            print("add_selection:", Atspi.Text.add_selection(text, 6, 10))
        r = Atspi.Text.get_selection(text, 0)
        print("selection:", r.start_offset, r.end_offset)
        e = node.get_editable_text_iface()
        d = Atspi.EditableText.delete_text(e, 6, 10)
        i = Atspi.EditableText.insert_text(e, 6, "BETA", 4)
        time.sleep(0.5); node.clear_cache_single()
        print("write:", d, i, repr(read()))
