# A logout with unsaved text. On Plasma KWin gets the call that ksmserver makes.
# On GNOME the real session manager shows its dialog. Nothing logs out. Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
K="/usr/bin/python3 type.py"; T="/usr/bin/python3 trayctl.py"; F=$HOME/a.md
ok() { if [ "$2" = "$3" ]; then echo "ok $1"; else echo "BAD $1: got '$2', want '$3'"; fi; }
if [ "$XDG_CURRENT_DESKTOP" != KDE ]; then
  M="busctl --user --no-pager call org.gnome.SessionManager /org/gnome/SessionManager org.gnome.SessionManager"
  # Without the autostart programs of this computer.
  mkdir "$HOME/none"
  XDG_CONFIG_DIRS="$HOME/none" /usr/libexec/gnome-session-service --session=ubuntu >"$HOME/session.log" 2>&1 & sleep 2
  $M Initialized; sleep 2
  held() { $M IsInhibited u 1; }
  # The labels that the shell shows in its dialog.
  dialog() {
    gs '(() => { const t = []; const f = a => { if (!a.visible) return; if (a.text) t.push(a.text); a.get_children().forEach(f); }; f(Main.layoutManager.modalDialogGroup); return t.join(" | "); })()'
  }
  echo "disk" > "$F"
  "$PROBE_ARG" "$F" >"$HOME/log" 2>&1 & p=$!; sleep 4
  echo "running: $($M IsSessionRunning)"
  ok "clean text does not object" "$(held)" "b false"
  $K ctrl+home text:a wait:1; ok "unsaved text objects" "$(held)" "b true"
  $K ctrl+w wait:0.6 ctrl+w wait:1.5; ok "also after closing" "$(held) $($T windows)" "b true 1"
  "$PROBE_ARG"; sleep 3
  { busctl --user --timeout=20 call org.gnome.SessionManager /org/gnome/SessionManager org.gnome.SessionManager Logout u 0 2>&1 | sed "s/^/logout: /"; } & sleep 7
  d=$(dialog); echo "dialog: $d"
  case $d in *Nativefy*unsaved*) echo "ok the dialog names it" ;; *) echo "BAD dialog" ;; esac
  $K esc wait:1; ok "cancelled, still runs" "$(kill -0 $p && echo yes)" yes
  $K ctrl+s wait:1; ok "saved" "$(cat "$F")" adisk
  ok "saved text does not object" "$(held)" "b false"
  $K ctrl+home text:b wait:1; ok "objects again" "$(held)" "b true"
  kill -9 $p; sleep 1; ok "gone with the program" "$(held)" "b false"
  sed 's/^/log: /' "$HOME/log"
  exit 0
fi
# Answers true once every window is gone. Writes the answer to a file.
logout() {
  rm -f "$HOME/answer"
  { busctl --user --timeout=60 call org.kde.KWin /Session org.kde.KWin.Session closeWaylandWindows >"$HOME/answer" 2>&1; } &
  sleep 3
}
answer() { cat "$HOME/answer"; }
QT_QPA_PLATFORM=wayland kded6 >/dev/null 2>&1 & sleep 3
busctl --user call org.kde.kded6 /kded org.kde.kded6 loadModule s statusnotifierwatcher >/dev/null
QT_QPA_PLATFORM=wayland plasmashell --no-respawn >/dev/null 2>&1 & sleep 12
echo "disk" > "$F"
"$PROBE_ARG" "$F" >"$HOME/log" 2>&1 & p=$!; sleep 4
$T shown

$K ctrl+home text:a wait:0.3 ctrl+w wait:0.6 ctrl+w wait:1.5
ok "unsaved text keeps a window" "$($T windows)" 1
logout; ok "the logout waits" "$(answer)" ""
$K ctrl+s wait:2; ok "saved in the prompt" "$(cat "$F")" adisk
ok "then the logout goes on" "$(answer)" "b true"
ok "no window" "$($T windows)" 0

"$PROBE_ARG"; sleep 3
$K ctrl+home text:b wait:0.5
logout; ok "an open window waits too" "$(answer)" ""
$K ctrl+w wait:9; ok "kept for later, no silent logout" "$(answer)" ""
$T click 1; sleep 3; $K ctrl+s wait:1
ok "the text is still there" "$(cat "$F")" badisk
kill -0 $p && kill $p
sed 's/^/log: /' "$HOME/log"
