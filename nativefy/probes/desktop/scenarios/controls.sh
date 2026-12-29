# Substitutions, autocorrect, Fix all and a disabled rule, by keyboard only.
# Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
K="/usr/bin/python3 type.py"; F=$HOME/a.md
start() { "$PROBE_ARG" "$F" >"$HOME/log" 2>&1 & p=$!; sleep 3; kill -0 $p || cat "$HOME/log"; }
stop() { kill $p; wait $p 2>/dev/null; }
shot() {
  [ "$XDG_CURRENT_DESKTOP" = KDE ] && return 0
  busctl --user call org.gnome.Shell.Screenshot /org/gnome/Shell/Screenshot org.gnome.Shell.Screenshot Screenshot bbs false false "$HOME/$1.png" >/dev/null
}
is() { [ "$(cat "$F")" = "$2" ] && echo "ok $1" || { echo "BAD $1"; cat "$F"; }; }
A='We saw the the cell  and a apple.'
printf '%s\n\n`teh` recieve\n' "$A" > "$F"; start
$K ctrl+shift+l wait:0.4 text:teh enter wait:0.2 text:the enter wait:0.3 ctrl+shift+y wait:0.3; shot substitutions
$K esc wait:0.3 "text:teh cat " wait:0.5 ctrl+s wait:0.3
is "autocorrect" "the cat $(printf '%s\n\n`teh` recieve' "$A")"
$K ctrl+z ctrl+z wait:0.3 ctrl+s wait:0.3; is "undo keeps the typed word" "teh $(printf '%s\n\n`teh` recieve' "$A")"
$K wait:1 ctrl+shift+a wait:0.5; shot preview
$K ctrl+shift+a wait:0.5 ctrl+s wait:0.3; is "fix all" "$(printf 'the We saw the cell and an apple.\n\n`teh` recieve')"
$K ctrl+z wait:0.3 ctrl+s wait:0.3; is "one undo" "teh $(printf '%s\n\n`teh` recieve' "$A")"
$K wait:1 f8 wait:0.3 f8 wait:0.3; shot card
$K ctrl+shift+t wait:1 ctrl+, wait:0.3 f4 wait:0.3 f2 f2 wait:0.4; shot rules
stop; sed 's/^/set /' "$XDG_CONFIG_HOME/nativefy/settings.toml"
