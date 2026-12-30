# Replace original in real editors, and what stops it. T08.
# Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
K="/usr/bin/python3 type.py"; T="/usr/bin/python3 trayctl.py"; W="/usr/bin/python3 writer.py --focus"
F=$HOME/t.txt; C=$XDG_CONFIG_HOME/nativefy/settings.toml
ok() { if [ "$2" = "$3" ]; then echo "ok $1"; else echo "BAD $1: got '$2', want '$3'"; fi; }
line() { sed -n 1p "$F"; }
stop() {
  for q in $(pgrep -u "$(id -u)" "$1"); do
    tr '\0' '\n' 2>/dev/null </proc/$q/environ | grep -qx "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" && kill -9 $q
  done; sleep 1
}
busctl --user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true
mkdir -p "$XDG_DATA_HOME/applications"
sed "s|^Exec=.*|Exec=$PROBE_ARG %f|" ../../packaging/nativefy.desktop > "$XDG_DATA_HOME/applications/nativefy.desktop"
yes=Add
if [ "$XDG_CURRENT_DESKTOP" = KDE ]; then
  yes=OK
  QT_QPA_PLATFORM=wayland kded6 >/dev/null 2>&1 & sleep 3
  busctl --user call org.kde.kded6 /kded org.kde.kded6 loadModule s statusnotifierwatcher >/dev/null
  QT_QPA_PLATFORM=wayland plasmashell --no-respawn >/dev/null 2>&1 & sleep 12
fi
"$PROBE_ARG" >"$HOME/log" 2>&1 & p=$!; sleep 4
$K ctrl+, wait:0.3 ctrl+shift+g wait:3; /usr/bin/python3 -c "import a11y; print('log: allowed in', a11y.click('$yes'))"; sleep 2
$K ctrl+, wait:0.3 text:draft wait:0.3
for editor in "gnome-text gnome-text-editor --standalone" "kate kate -n" "kwrite kwrite"; do
  set -- $editor; name=$1; shift
  printf 'Caf\303\251 \360\237\247\254 teh cell.\n' > "$F"
  QT_QPA_PLATFORM=wayland "$@" "$F" >/dev/null 2>&1 & sleep 6
  $W t.txt; sleep 0.5
  # Nativefy is open behind it. Its own draft must come back.
  $K ctrl+a wait:0.4 ctrl+alt+a wait:1.5 2 wait:3 ctrl+1 wait:0.8 ctrl+shift+e wait:1.2
  $W t.txt; sleep 0.5; $K ctrl+s wait:0.6
  ok "$name, replaced" "$(line)" "$(printf 'Caf\303\251 \360\237\247\254 the cell.')"
  $K ctrl+z ctrl+z wait:0.3 ctrl+s wait:0.6
  ok "$name, two undos" "$(line)" "$(printf 'Caf\303\251 \360\237\247\254 teh cell.')"
  # From the tray and back to it. The editor then has the focus by itself.
  $W Nativefy; sleep 0.5; $K ctrl+w wait:0.5 ctrl+w wait:1; $W t.txt; sleep 0.5
  $K ctrl+a wait:0.4 ctrl+alt+a wait:2.5 2 wait:3 ctrl+1 wait:0.8 ctrl+shift+e wait:1.5 ctrl+s wait:0.6
  ok "$name, from the tray" "$(line)" "$(printf 'Caf\303\251 \360\237\247\254 the cell.')"
  # The unsaved draft keeps a minimized window.
  ok "$name, only the minimized window" "$($T windows)" 1
  # The text changes before the write. Then nothing is written.
  $K ctrl+a wait:0.4 ctrl+alt+a wait:2.5 1 wait:2.5 ctrl+end text:x wait:0.3
  $W t.txt; sleep 0.5; $K ctrl+end text:y wait:0.3; $W Nativefy; sleep 0.5
  $K ctrl+shift+e wait:1.2; $W t.txt; sleep 0.5; $K ctrl+s wait:0.6
  ok "$name, a changed text is left alone" "$(tr -d '\n' <"$F")" "$(printf 'Caf\303\251 \360\237\247\254 the cell.y')"
  $W Nativefy; sleep 0.5; $K ctrl+shift+x wait:0.3 ctrl+b wait:0.3
  stop "$name"
done
# An excluded program is not read.
printf 'secret\n' > "$F"; gnome-text-editor --standalone "$F" >/dev/null 2>&1 & sleep 5; $W t.txt; sleep 0.5
$K ctrl+a wait:0.4 ctrl+alt+a wait:1.5 6 wait:0.5; $W t.txt; sleep 0.5
$K ctrl+a wait:0.4 ctrl+alt+a wait:1.5 1 wait:1.5 ctrl+shift+c wait:0.4
ok "exclusion stored" "$(grep -c 'gnome-text-editor' "$C")" 1
$W t.txt; sleep 0.5; $K ctrl+end ctrl+v wait:0.5 ctrl+s wait:0.5
ok "excluded text was not taken" "$(grep -o secret "$F" | wc -l)" 1
kill -0 $p && echo "ok still runs"; sed 's/^/log: /' "$HOME/log"
