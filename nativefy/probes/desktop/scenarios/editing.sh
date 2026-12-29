# Find and replace, looks, modes, menu and changed keys, by keyboard only.
# Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
K="/usr/bin/python3 type.py"; F=$HOME/a.md; C=$XDG_CONFIG_HOME/nativefy/settings.toml
start() { "$PROBE_ARG" "$F" >"$HOME/log" 2>&1 & p=$!; sleep 3; kill -0 $p || cat "$HOME/log"; }
stop() { kill $p; wait $p 2>/dev/null; }
shot() {
  [ "$XDG_CURRENT_DESKTOP" = KDE ] && return 0
  busctl --user call org.gnome.Shell.Screenshot /org/gnome/Shell/Screenshot org.gnome.Shell.Screenshot Screenshot bbs false false "$HOME/$1.png" >/dev/null
}
is() { [ "$(cat "$F")" = "$2" ] && echo "ok $1" || { echo "BAD $1"; cat "$F"; }; }
has() { grep -q "$2" "$C" && echo "ok $1" || { echo "BAD $1"; cat "$C"; }; }
{ echo 'A cat, a Cat and `cat`.'; for i in 1 2 3 4 5 6 7 8 9 10; do printf '\nParagraph %s has teh words that a long line needs before it reaches the right edge of the window and breaks into two.\n' $i; done; } > "$F"
A=$(cat "$F"); start
$K ctrl+f wait:0.3 text:cat enter wait:0.4; shot find
$K ctrl+h wait:0.3 text:dog enter wait:0.3 ctrl+s wait:0.4
is "replace one" "$(echo "$A" | sed '1s/cat/dog/')"
$K ctrl+shift+h wait:0.4; shot replace-preview
$K ctrl+shift+h wait:0.4 ctrl+s wait:0.4; is "replace all" "$(echo "$A" | sed '1s/cat/dog/Ig')"
$K ctrl+z wait:0.2 ctrl+z wait:0.2 ctrl+s wait:0.4; is "undo both" "$A"
$K esc wait:0.2 ctrl+home wait:0.2 text:x wait:0.2 ctrl+s wait:0.4; is "escape gives the text the keys" "x$A"
$K ctrl+z wait:0.2 ctrl+s wait:0.3 ctrl+= wait:0.2 ctrl+= wait:0.4; has "zoom" "zoom = 125"
$K ctrl+0 wait:0.3 ctrl+, wait:0.3 f4 wait:0.3 shift+f2 wait:0.2 ctrl+shift+k wait:0.4; has "line numbers" "line_numbers = true"
shot view
$K f2 f2 wait:0.2 ctrl+shift+k wait:0.2 f2 wait:0.2 ctrl+shift+k wait:0.4; has "serif" 'font = "serif"'
$K esc wait:0.4; shot serif
$K f10 wait:0.5; shot focus
$K f10 wait:0.3 f11 wait:1.5; shot fullscreen
$K f11 wait:1 menu wait:0.4; shot menu
$K esc wait:0.2 ctrl+, wait:0.2 f4 wait:0.1 f4 wait:0.1 f4 wait:0.1 f4 wait:0.3 f2 f2 wait:0.2 ctrl+shift+k wait:0.3 ctrl+o wait:0.4; shot conflict
$K f6 wait:0.4; has "changed key" 'save = "F6"'
$K esc wait:0.2 ctrl+home wait:0.2 text:y wait:0.2 ctrl+s wait:0.4; is "old key does nothing" "$A"
$K f6 wait:0.4; is "new key saves" "y$A"
stop; start
$K wait:0.3 ctrl+home text:z wait:0.2 f6 wait:0.4; is "kept after a restart" "zy$A"
shot restarted; stop; sed 's/^/set /' "$C"
