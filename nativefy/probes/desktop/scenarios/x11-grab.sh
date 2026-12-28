: "${PROBE_DIR:?run through iso.sh}"
cd $PROBE_DIR; . ./gs.sh; desktop_ready; . ./xdisplay.sh
/usr/bin/python3 xgrab.py & g=$!; sleep 1
/usr/bin/python3 win.py wayland-focus & w=$!; sleep 4
echo "--- press with a Wayland window focused"; /usr/bin/python3 inject.py key; sleep 1; /usr/bin/python3 inject.py key; sleep 2
GDK_BACKEND=x11 /usr/bin/python3 win.py x11-focus & v=$!; sleep 4
echo "--- press with an XWayland window focused"; /usr/bin/python3 inject.py key; sleep 2
kill $g $w $v
