: "${PROBE_DIR:?run through iso.sh}"
cd $PROBE_DIR; . ./gs.sh; desktop_ready
state(){ busctl --user get-property org.kde.StatusNotifierWatcher /StatusNotifierWatcher org.kde.StatusNotifierWatcher IsStatusNotifierHostRegistered 2>&1
  busctl --user get-property org.kde.StatusNotifierWatcher /StatusNotifierWatcher org.kde.StatusNotifierWatcher RegisteredStatusNotifierItems 2>&1
  [ $XDG_CURRENT_DESKTOP = KDE ] || gs 'Object.keys(Main.panel.statusArea).join(" ")'; }
if [ $XDG_CURRENT_DESKTOP = KDE ]; then
  echo "--- kwin only, no tray host"; timeout 6 /usr/bin/python3 sni.py
  /usr/bin/python3 sni.py & s=$!; sleep 1
  echo "--- start private kded6 and plasmashell"
  QT_QPA_PLATFORM=wayland kded6 >/dev/null 2>&1 & sleep 3; busctl --user call org.kde.kded6 /kded org.kde.kded6 loadModule s statusnotifierwatcher; sleep 2; state
  QT_QPA_PLATFORM=wayland plasmashell --no-respawn >/dev/null 2>&1 & sleep 10
  echo "--- item started after the host"; kill $s; /usr/bin/python3 sni.py & s=$!; sleep 2; state
else
  /usr/bin/python3 sni.py & s=$!; sleep 3; state
  if [ "${PROBE_MODE:-ubuntu}" = ubuntu ]; then
    echo "--- extension disabled"; gnome-extensions disable ubuntu-appindicators@ubuntu.com; sleep 3; state
    echo "--- extension enabled again"; gnome-extensions enable ubuntu-appindicators@ubuntu.com; sleep 4; state; sleep 6; state
  fi
fi
kill $s 2>/dev/null
