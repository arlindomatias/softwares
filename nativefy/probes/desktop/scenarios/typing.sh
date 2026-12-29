# Dead keys, or an ibus input method, in the release binary.
# Needs PROBE_ARG with the binary, PROBE_PRE=input-pre.sh and BASE_DIR/variant.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
F=$HOME/a.txt; K="/usr/bin/python3 type.py"; v=$(cat "$HOME/../../variant")
# KWin starts ibus through its panel. GNOME needs a daemon here.
if [ "$v" != br ]; then
  [ "$XDG_CURRENT_DESKTOP" = KDE ] || timeout 3 ibus engine >/dev/null 2>&1 || ibus-daemon -d --panel disable
  for _ in 1 2 3 4 5 6 7 8; do timeout 2 ibus engine 2>/dev/null | grep -q . && break; sleep 1; done
fi
printf 'x' > "$F"; "$PROBE_ARG" "$F" >"$HOME/log" 2>&1 & p=$!; sleep 3
[ "$v" = br ] || { ibus engine table:cangjie5; sleep 1; echo "engine: $(ibus engine)"; }
$K end
if [ "$v" = br ]; then $K [ a "'" a ";" [ shift+e wait:0.5 ctrl+s; else $K a wait:0.4 " " wait:0.6 a b wait:0.4 " " wait:0.6 a wait:0.4 esc wait:0.4 ctrl+s; fi
echo "saved: $(cat "$F")"
$K ctrl+z wait:0.2 ctrl+s; echo "undone: $(cat "$F")"; cat "$HOME/log"; kill $p
