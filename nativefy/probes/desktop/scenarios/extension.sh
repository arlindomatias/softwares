: "${PROBE_DIR:?run through iso.sh}"
cd $PROBE_DIR; . ./gs.sh; desktop_ready
call(){ busctl --user call org.gnome.Shell /io/nativefy/Probe io.nativefy.Probe "$@" 2>&1; }
gnome-extensions info probe@nativefy.invalid | grep -E 'State|Enabled'
/usr/bin/python3 source.py & s=$!; sleep 4; echo "focus at start: $(gs "String(global.display.focus_window?.title)")"
/usr/bin/python3 inject.py key; sleep 1; /usr/bin/python3 inject.py key; sleep 1
/usr/bin/python3 win.py other-window & w=$!; sleep 4
/usr/bin/python3 inject.py move 800 500
echo "focus: $(gs 'String(global.display.focus_window?.title)')"
echo "ReadPrimary: $(call ReadPrimary)"
echo "PlaceAtPointer: $(call PlaceAtPointer s other-window)"; sleep 1
gs 'JSON.stringify(global.get_window_actors().map(a => [a.meta_window.title, a.meta_window.get_frame_rect().x, a.meta_window.get_frame_rect().y]))'
echo "--- disabled"; gnome-extensions disable probe@nativefy.invalid; sleep 2; echo "ReadPrimary: $(call ReadPrimary)"
kill $s $w
