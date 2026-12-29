# Drives the release binary by keyboard: accept, undo, redo, save and reopen.
# Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
F=$HOME/a.md; K="/usr/bin/python3 type.py"
printf 'We saw teh cell.\r\n\r\nIt was teh `teh` end.\n' > "$F"; cp "$F" "$HOME/first.md"
printf 'We saw the cell.\r\n\r\nIt was the `teh` end.\n' > "$HOME/fixed.md"
start() { "$PROBE_ARG" "$F" >"$HOME/log" 2>&1 & p=$!; sleep 2.5; }
same() { cmp -s "$F" "$HOME/$2" && echo "ok $1" || { echo "BAD $1"; od -c "$F" | head -8; cat "$HOME/log"; }; }
start
$K f8 wait:0.2 ctrl+1 wait:1.5 f8 wait:0.2 ctrl+1 wait:0.3 ctrl+s; same "accept and save" fixed.md
$K ctrl+z ctrl+z wait:0.2 ctrl+s; same "undo and save" first.md
$K ctrl+y ctrl+y wait:0.2 ctrl+s; same "redo and save" fixed.md
kill $p; wait $p 2>/dev/null; start
printf 'Rapid typing here. %s' "$(cat "$HOME/fixed.md"; echo .)" | head -c -1 > "$HOME/rapid.md"
GAP=0.004 $K "text:Rapid typing here. " wait:0.2 ctrl+s; same "reopen, fast typing and save" rapid.md
kill $p; wait $p 2>/dev/null
ls "$HOME" | grep -c backup | sed 's/^/backups: /'
