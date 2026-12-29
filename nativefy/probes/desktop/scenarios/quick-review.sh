# The global shortcut, its menu and the way back by clipboard. T04 and T08.
# Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
K="/usr/bin/python3 type.py"; T="/usr/bin/python3 trayctl.py"; W="/usr/bin/python3 writer.py"
D=$HOME/draft.md; O=$HOME/other; C=$XDG_CONFIG_HOME/nativefy/settings.toml
ok() { if [ "$2" = "$3" ]; then echo "ok $1"; else echo "BAD $1: got '$2', want '$3'"; fi; }
press() { /usr/bin/python3 -c "import a11y; print(a11y.click('$1'))"; }
mkdir -p "$XDG_DATA_HOME/applications"
sed "s|^Exec=.*|Exec=$PROBE_ARG %f|" ../../packaging/nativefy.desktop > "$XDG_DATA_HOME/applications/nativefy.desktop"
case $XDG_CURRENT_DESKTOP in KDE) yes=OK; no=Cancel ;; *) yes=Add; no=Cancel ;; esac
echo 'my draft' > "$D"
"$PROBE_ARG" "$D" >"$HOME/log" 2>&1 & p=$!; sleep 4
$K ctrl+, wait:0.3
# A refusal turns the switch off. Plasma does not ask a second time.
if [ "$XDG_CURRENT_DESKTOP" != KDE ]; then
  $K ctrl+shift+g wait:3; echo "log: refused in $(press $no)"; sleep 2
  ok "a refusal is kept" "$(grep -c 'global_shortcut = true' "$C")" 0
fi
$K ctrl+shift+g wait:3; echo "log: allowed in $(press $yes)"; sleep 2
ok "the choice is stored" "$(grep -c 'global_shortcut = true' "$C")" 1
$K ctrl+, wait:0.3 ctrl+home text:x wait:0.5
# Another editor holds the text and has the focus.
$W "$O" "We saw teh cell. An teh end." >/dev/null 2>&1 & w=$!; sleep 4
$K ctrl+a wait:0.4 ctrl+alt+a wait:1.5 2 wait:3 ctrl+1 wait:1.5 f8 wait:0.4 ctrl+1 wait:0.6 ctrl+shift+c wait:0.6
$W --focus other-editor; sleep 1; $K ctrl+a ctrl+v wait:0.6
ok "spelling fixed and pasted back" "$(cat "$O")" "We saw the cell. An the end."
# Copy, then the clipboard entry. The draft is still there, unsaved.
$K ctrl+a ctrl+c wait:0.3 ctrl+alt+a wait:1.5 4 wait:2.5 ctrl+end text:z wait:0.3 ctrl+shift+c wait:0.5
$W --focus other-editor; sleep 1; $K ctrl+a ctrl+v wait:0.6
ok "clipboard entry" "$(cat "$O")" "We saw the cell. An the end.z"
# Escape reads nothing and leaves the typed draft.
$K ctrl+a wait:0.3 ctrl+alt+a wait:1.5 text:q esc wait:0.3 ctrl+b wait:0.4 ctrl+s wait:0.8
ok "the draft was kept apart" "$(cat "$D")" "xmy draft"
# The menu also opens the window again.
$K ctrl+w wait:1.5; $W --focus other-editor; sleep 1
if kill -0 $p; then
  $K ctrl+a wait:0.3 ctrl+alt+a wait:2.5 enter wait:2.5 ctrl+end text:y wait:0.3 ctrl+shift+c wait:0.5
  $W --focus other-editor; sleep 1; $K ctrl+a ctrl+v wait:0.6
  ok "from a closed window" "$(cat "$O")" "We saw the cell. An the end.zy"
fi
ok "nothing else on disk" "$(grep -rl 'saw the' "$HOME" "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" 2>/dev/null | grep -v "^$O$" | wc -l)" 0
sed 's/^/log: /' "$HOME/log"
