#!/bin/sh
set -eu
desk=$1; script=$2
# Refuse to run unless bus and display are private.
case $DBUS_SESSION_BUS_ADDRESS in *"/run/user/"*) echo "live bus, abort" >&2; exit 1 ;; esac
case $XDG_RUNTIME_DIR in /run/*) echo "live runtime dir, abort" >&2; exit 1 ;; esac
[ -z "${DISPLAY:-}" ] || { echo "live DISPLAY, abort" >&2; exit 1; }
# A private stand-in for the system bus keeps logind and others out of reach.
export DBUS_SYSTEM_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS"
[ -z "${PROBE_PRE:-}" ] || . "$PROBE_DIR/$PROBE_PRE"
if [ "$desk" = gnome ]; then
  env -u WAYLAND_DISPLAY gnome-shell --headless --unsafe-mode --mode="${PROBE_MODE:-ubuntu}" \
    --wayland-display wayland-iso --virtual-monitor "$PROBE_SIZE" >"$XDG_RUNTIME_DIR/../compositor.log" 2>&1 &
else
  env -u WAYLAND_DISPLAY KWIN_WAYLAND_NO_PERMISSION_CHECKS=1 KWIN_SCREENSHOT_NO_PERMISSION_CHECKS=1 kwin_wayland --virtual --no-lockscreen \
    --socket wayland-iso --width "${PROBE_SIZE%x*}" --height "${PROBE_SIZE#*x}" --xwayland "$PROBE_DIR/appenv.sh" >"$XDG_RUNTIME_DIR/../compositor.log" 2>&1 &
fi
comp=$!
cleanup() {
  kill $comp 2>/dev/null || true
  wait $comp 2>/dev/null || true
  # Stop helpers that carry this session's private runtime directory, by PID.
  for e in /proc/[0-9]*/environ; do
    p=${e#/proc/}; p=${p%/environ}
    [ "$p" = $$ ] && continue
    if tr '\0' '\n' 2>/dev/null <"$e" | grep -qx "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR"; then
      case $(cat /proc/$p/comm 2>/dev/null) in dbus-daemon|timeout|dbus-run-sessio|grep|tr|cat) ;; *) kill $p 2>/dev/null || true ;; esac
    fi
  done
}
trap cleanup EXIT
for _ in $(seq 100); do [ -S "$XDG_RUNTIME_DIR/wayland-iso" ] && break; sleep 0.2; done
[ -S "$XDG_RUNTIME_DIR/wayland-iso" ] || { echo "no compositor socket" >&2; exit 1; }
sleep 4
echo "isolated: bus=${DBUS_SESSION_BUS_ADDRESS%%,*} display=$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
/bin/sh "$script"
