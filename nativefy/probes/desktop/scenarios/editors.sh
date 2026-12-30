# Selected text and targeted writes in real editors.
# Needs PROBE_ARG with the path of the `field` example of nativefy-platform.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
K="/usr/bin/python3 type.py"; F=$HOME/t.txt
on() { busctl --user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b "$1"; }
line() { $K ctrl+s wait:0.6; echo "  file: $(sed -n 1p "$F")"; }
# Only processes of this private session.
stop() {
  for q in $(pgrep -u "$(id -u)" "$1"); do
    tr '\0' '\n' 2>/dev/null </proc/$q/environ | grep -qx "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" && kill -9 $q
  done; sleep 1
}
try() {
  name=$1; shift
  # An emoji before the word tells characters from UTF-16 units and bytes.
  printf 'Caf\303\251 \360\237\247\254 teh cell.\nSecond line.\n' > "$F"
  "$@" >/dev/null 2>&1 & e=$!; sleep "${WAIT:-6}"
  /usr/bin/python3 writer.py --focus t.txt 2>/dev/null; sleep 0.5
  $K ctrl+home wait:0.2 ctrl+right ctrl+right ctrl+right left ctrl+shift+left wait:0.4
  # Headless GNOME has a keyboard, and so a focus, only while keys are sent.
  $K wait:7 & k=$!; sleep 2
  echo "RUN $name"; timeout 20 "$PROBE_ARG" "$(printf 'th\303\251 \360\237\247\254 big')" 2>/dev/null; wait $k; line
  $K ctrl+z wait:0.4; line; $K ctrl+z wait:0.4; line
  # Another edit after the read must stop the write.
  $K ctrl+home ctrl+shift+right wait:0.3
  $K wait:2.5 end text:x wait:5 & k=$!; sleep 2
  timeout 20 "$PROBE_ARG" NEW 3500 2>/dev/null; wait $k; line
  stop "$name"
}
unset QT_LINUX_ACCESSIBILITY_ALWAYS_ON
on true; echo "RUN accessibility on"
try gnome-text gnome-text-editor --standalone "$F"
try kate env QT_QPA_PLATFORM=wayland kate -n "$F"
try kwrite env QT_QPA_PLATFORM=wayland kwrite "$F"
WAIT=14; try cursor /usr/bin/cursor --ozone-platform=wayland --user-data-dir="$HOME/cur" --password-store=basic --disable-gpu --disable-workspace-trust --wait "$F"; WAIT=
# Qt programs show nothing then. GTK 4 programs still do.
on false; echo "RUN accessibility off"
try kate env QT_QPA_PLATFORM=wayland kate -n "$F"
