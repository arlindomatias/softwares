: "${PROBE_DIR:?run through iso.sh}"
cd $PROBE_DIR; . ./gs.sh; desktop_ready
. ./xdisplay.sh
focus(){ [ $XDG_CURRENT_DESKTOP = KDE ] || gs 'String(global.display.focus_window && global.display.focus_window.title)'; }
xread(){ [ -n "${DISPLAY:-}" ] || return 0; for sel in clipboard primary; do echo "xclip $sel: '$(timeout 5 xclip -o -selection $sel 2>&1)'"; done; }
/usr/bin/python3 source.py & s=$!
sleep 4
/usr/bin/python3 inject.py key; sleep 1; /usr/bin/python3 inject.py key; sleep 1
focus
echo "--- X11 client, no window, never focused"; xread
echo "--- Wayland client, no window"; /usr/bin/python3 reader.py none
echo "--- data-control read"; /usr/bin/python3 datacontrol.py read
echo "--- Wayland client opens a window, no activation token"; /usr/bin/python3 reader.py window & r=$!; sleep 2; focus; wait $r
echo "--- unfocused write through GTK"
/usr/bin/python3 - <<'PY' &
import gi; gi.require_version("Gtk","4.0")
from gi.repository import Gtk,Gdk,GLib
Gtk.init(); d=Gdk.Display.get_default(); l=GLib.MainLoop()
def w():
    d.get_clipboard().set("GTK-WRITE"); d.get_primary_clipboard().set("GTK-WRITE")
GLib.timeout_add(1000,w); GLib.timeout_add(8000,l.quit); l.run()
PY
g=$!; sleep 3; /usr/bin/python3 reader.py window; wait $g
if [ -n "${DISPLAY:-}" ]; then
  echo "--- unfocused X11 write"
  echo -n X11-WRITE | xclip -i -selection clipboard >/dev/null 2>&1
  echo -n X11-WRITE | xclip -i -selection primary >/dev/null 2>&1
  sleep 1; /usr/bin/python3 reader.py window
fi
echo "--- data-control write"; /usr/bin/python3 datacontrol.py write & d=$!
sleep 2; /usr/bin/python3 reader.py window
kill $d $s 2>/dev/null
