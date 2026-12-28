# Sets DISPLAY to the Xwayland of this private session only.
if [ "$XDG_CURRENT_DESKTOP" = KDE ]; then
  X=$(sed -n 's/^DISPLAY=//p' "$XDG_RUNTIME_DIR/../appenv")
  [ -n "$X" ] && [ "$X" != ":0" ] && export DISPLAY="$X"
else
  for p in $(pgrep -x Xwayland); do
    tr '\0' '\n' </proc/$p/environ 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" || continue
    X=$(tr '\0' '\n' </proc/$p/cmdline | grep -m1 -E '^:[0-9]+$')
    [ "$X" != ":0" ] && export DISPLAY="$X" XAUTHORITY="$(tr '\0' '\n' </proc/$p/cmdline | grep -A1 -x -- -auth | tail -1)"
  done
fi
echo "private X display: ${DISPLAY:-none}"
