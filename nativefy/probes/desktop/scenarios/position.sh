: "${PROBE_DIR:?run through iso.sh}"
cd $PROBE_DIR; . ./gs.sh; desktop_ready; . ./xdisplay.sh
kw(){ id=$(busctl --user call org.kde.KWin /Scripting org.kde.kwin.Scripting loadScript s $PROBE_DIR/$1 | awk '{print $2}')
  busctl --user call org.kde.KWin /Scripting/Script$id org.kde.kwin.Script run >/dev/null; sleep 1
  busctl --user call org.kde.KWin /Scripting org.kde.kwin.Scripting unloadScript s $PROBE_DIR/$1 >/dev/null; }
report(){ if [ $XDG_CURRENT_DESKTOP = KDE ]; then
    : > /dev/null; n=$(grep -c PROBE $XDG_RUNTIME_DIR/../compositor.log); kw kwin_report.js; grep PROBE $XDG_RUNTIME_DIR/../compositor.log | tail -n +$((n+1))
  else gs '(() => { const [x, y] = global.get_pointer(); return JSON.stringify([x, y, global.get_window_actors().map(a => [a.meta_window.title, a.meta_window.get_frame_rect().x, a.meta_window.get_frame_rect().y])]); })()'; fi; }
/usr/bin/python3 inject.py move 640 420; sleep 1
echo "--- windows ask for 500,300 with pointer near 640,420"
GDK_BACKEND=wayland /usr/bin/python3 win.py probe-wl & a=$!
GDK_BACKEND=x11 /usr/bin/python3 win.py probe-x11 & b=$!
sleep 3; report
for p in "640 420" "100 700" "1100 120"; do /usr/bin/python3 inject.py move $p; sleep 1; echo "pointer moved to $p, xdotool: $(xdotool getmouselocation)"; done
/usr/bin/python3 inject.py move 640 420; sleep 1
if [ $XDG_CURRENT_DESKTOP = KDE ]; then
  echo "--- KWin script moves the Wayland window to the cursor"; kw kwin_move.js; report
  kill $a; sleep 1
  echo "--- KWin window rule: placement under mouse"
  cat > $XDG_CONFIG_HOME/kwinrulesrc <<R
[1]
Description=probe
placement=7
placementrule=2
wmclass=probe-rule
wmclassmatch=1
[General]
count=1
rules=1
R
  busctl --user call org.kde.KWin /KWin org.kde.KWin reconfigure; sleep 2
  /usr/bin/python3 inject.py move 900 600; sleep 1
  GDK_BACKEND=wayland /usr/bin/python3 win.py probe-rule & c=$!; sleep 3; report; kill $c
else
  echo "--- shell (as an extension could) moves the Wayland window to the pointer"
  gs '(() => { const [x, y] = global.get_pointer(); global.get_window_actors().map(a => a.meta_window).filter(w => w.title === "probe-wl").forEach(w => w.move_frame(true, x, y)); return "ok"; })()'
  sleep 1; report
  kill $a
fi
kill $b 2>/dev/null
