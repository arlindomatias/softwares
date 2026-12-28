: "${PROBE_DIR:?run through iso.sh}"
cd $PROBE_DIR; . ./gs.sh; desktop_ready
busctl --user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true
for v in 4 3; do
  echo "--- GTK$v"; /usr/bin/python3 fields.py $v & f=$!; sleep 5; timeout 30 /usr/bin/python3 atspi_rw.py probe-gtk$v; kill $f; sleep 1
done
qt(){ echo "--- Qt kdialog $1"; shift; kdialog "$@" >/dev/null 2>&1 & k=$!; sleep 5; timeout 30 /usr/bin/python3 atspi_rw.py kdialog; kill $k; sleep 1; }
printf 'alpha beta readonly file' > $XDG_RUNTIME_DIR/synthetic.txt
qt "editable box" --textinputbox prompt "alpha beta qt"
qt "read only viewer" --textbox $XDG_RUNTIME_DIR/synthetic.txt
qt "password" --password prompt
echo "--- access denied: GTK4 app started with NO_AT_BRIDGE / GTK_A11Y=none"
GTK_A11Y=none NO_AT_BRIDGE=1 /usr/bin/python3 fields.py 4 & f=$!; sleep 5; timeout 30 /usr/bin/python3 atspi_rw.py probe-gtk4; kill $f
busctl --user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true
kdialog --textinputbox prompt "alpha beta qt" >/dev/null 2>&1 & k=$!; sleep 5
echo "--- Qt focused"; timeout 30 /usr/bin/python3 atspi_qt.py kdialog
kill $k; sleep 1
kdialog --textinputbox prompt "alpha beta qt" >/dev/null 2>&1 & k=$!; sleep 4
/usr/bin/python3 win.py other-window & w=$!; sleep 4
echo "--- Qt while another window is open above"; timeout 30 /usr/bin/python3 atspi_qt.py kdialog
kill $k $w; sleep 1
echo "--- Qt started with accessibility off"
busctl --user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b false
env -u QT_LINUX_ACCESSIBILITY_ALWAYS_ON kdialog --textinputbox prompt "alpha beta qt" >/dev/null 2>&1 & k=$!; sleep 5; timeout 30 /usr/bin/python3 atspi_rw.py kdialog 2>&1 | tail -1
busctl --user get-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled
kill $k
