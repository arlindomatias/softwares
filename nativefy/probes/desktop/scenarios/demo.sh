# The demo, both dialects and the settings after a restart.
# Needs PROBE_ARG with the path of the nativefy binary.
: "${PROBE_DIR:?run through iso.sh}"
cd "$PROBE_DIR"; . ./gs.sh; desktop_ready
K="/usr/bin/python3 type.py"; F=$HOME/a.txt
start() { "$PROBE_ARG" "$F" >"$HOME/log" 2>&1 & p=$!; sleep 3; kill -0 $p || cat $HOME/log; }; stop() { kill $p; wait $p 2>/dev/null; }
printf 'The colour and the color of the cell.' > $F; start
$K f8 wait:0.3 ctrl+1 wait:0.3 ctrl+s; echo "US: $(cat $F)"; $K ctrl+z wait:0.3 ctrl+, wait:0.3 ctrl+e wait:1 esc wait:0.3 ctrl+s wait:0.3; stop
sed 's/^/set /' $XDG_CONFIG_HOME/nativefy/settings.toml; start; $K f8 wait:0.3 ctrl+1 wait:0.3 ctrl+s; echo "t01 GB after restart: $(cat $F)"; stop
cp $PROBE_DIR/../../packaging/demo.md $HOME/d.md; F=$HOME/d.md; printf 'schema_version = 1\n' > $XDG_CONFIG_HOME/nativefy/settings.toml; start; for i in 1 2 3 4 5 6 7 8 9; do $K f8 wait:0.2 ctrl+1 wait:0.8; done; $K ctrl+s; sed 's/^/demo /' $F; stop
