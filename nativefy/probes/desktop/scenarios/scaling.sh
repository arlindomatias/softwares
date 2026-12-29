# Underlines, clicks and wrapping at PROBE_SCALE on a screen of PROBE_SIZE real pixels.
# Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
[ "$XDG_CURRENT_DESKTOP" = KDE ] && kscreen-doctor output.1.scale.$PROBE_SCALE && sleep 1
/usr/bin/python3 underlines.py "$PROBE_ARG" "$HOME"
