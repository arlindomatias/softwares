# Close to the tray, reopen, quit, second launches and memory. T04, T08 and T14.
# Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
K="/usr/bin/python3 type.py"; T="/usr/bin/python3 trayctl.py"; F=$HOME/a.md
C=$XDG_CONFIG_HOME/nativefy/settings.toml
ok() { if [ "$2" = "$3" ]; then echo "ok $1"; else echo "BAD $1: got '$2', want '$3'"; fi; }
start() { "$PROBE_ARG" "$@" >"$HOME/log" 2>&1 & p=$!; sleep 3; kill -0 $p || cat "$HOME/log"; }
alive() { kill -0 $p 2>/dev/null && echo yes || echo no; }
engine() { pgrep -P $p >/dev/null && echo yes || echo no; }
# Decimal MB of PSS and RSS, over the program and its analyzer.
memory() {
  for q in $p $(pgrep -P $p); do cat /proc/$q/smaps_rollup; done |
    awk -v n="$1" '/^Pss:/{p+=$2} /^Rss:/{r+=$2} END{printf "mem %s: pss %.1f rss %.1f MB\n", n, p*1.024/1000, r*1.024/1000}'
}
# CPU seconds and context switches of every thread in one minute.
idle() {
  s() { cat /proc/$p/task/*/status | awk '/ctxt_switches/{n+=$2} END{print n}'; }
  t() { awk '{print $14+$15}' /proc/$p/stat; }
  a=$(s); b=$(t); sleep 60
  echo "idle $1: $(( $(s) - a )) switches, $(( $(t) - b )) ticks of 10 ms in 60 s"
}
if [ "$XDG_CURRENT_DESKTOP" = KDE ]; then
  start; $K wait:0.5 ctrl+w wait:1; ok "no tray, still runs" "$(alive)" yes
  "$PROBE_ARG"; ok "no tray, a launch is forwarded" "$?" 0
  $K wait:1 ctrl+q wait:1; ok "ctrl+q quits" "$(alive)" no
  QT_QPA_PLATFORM=wayland kded6 >/dev/null 2>&1 & sleep 3
  busctl --user call org.kde.kded6 /kded org.kde.kded6 loadModule s statusnotifierwatcher >/dev/null
  QT_QPA_PLATFORM=wayland plasmashell --no-respawn >/dev/null 2>&1 & sleep 12
fi
awk 'BEGIN{for(i=1;i<=100;i++) printf "%sThe team measured sample %d with great care%s.%s", "", i, i%10?"":" as we recieve it", i%10?" ":"\n\n"}' > "$F"
start "$F"; sleep 3
$T shown; ok "engine runs apart" "$(engine)" yes
memory "window, 1000 words"
$K wait:0.3 ctrl+w wait:2; ok "closed, still runs" "$(alive)" yes
ok "engine gone" "$(engine)" no
ok "no window" "$($T windows)" 0
sleep 30; memory "tray only, clean file"; idle "tray only"
$T click 1; sleep 3; ok "tray opens a window" "$($T windows)" 1
$K wait:0.5 ctrl+home text:x wait:0.3 ctrl+s wait:0.6; ok "it takes keys" "$(head -c 1 "$F")" x
# Unsaved text waits in memory. A second launch brings it back.
$K ctrl+home text:y wait:0.3 ctrl+w wait:0.6; ok "asks first" "$($T windows)" 1
$K ctrl+w wait:1.5; ok "kept for later, minimized" "$($T windows)" 1
$T title; "$PROBE_ARG"; sleep 3; ok "a launch reopens it" "$($T windows)" 1
$K wait:0.3 ctrl+s wait:0.6; ok "the text came back" "$(head -c 2 "$F")" yx
# Many launches at once, while hidden.
$K ctrl+w wait:1.5
i=0; while [ $i -lt 8 ]; do "$PROBE_ARG" "$F" & l="$l $!"; i=$((i+1)); done; wait $l; sleep 3
ok "one window after 8 launches" "$($T windows)" 1
ok "one program after 8 launches" "$(pgrep -x nativefy | while read q; do tr '\0' '\n' </proc/$q/environ 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" && echo $q; done | wc -l)" 1
$T click 6; sleep 1; ok "tray changes the variant" "$(grep -c en-GB "$C")" 1
# Quit from the tray asks about unsaved text.
$K wait:0.5 ctrl+home text:z wait:0.3 ctrl+w wait:0.6 ctrl+w wait:1.5
$T click 10; sleep 3; ok "quit asks first" "$(alive) $($T windows)" "yes 1"
$K wait:0.5 ctrl+d wait:1.5; ok "discard quits" "$(alive)" no
ok "discard left the file" "$(head -c 2 "$F")" yx
ok "no analyzer left" "$(pgrep -f nativefy-engine -u "$(id -u)" | wc -l)" 0
ls "$XDG_CONFIG_HOME/autostart" 2>/dev/null | sed 's/^/BAD autostart: /'
sed 's/^/log: /' "$HOME/log"
