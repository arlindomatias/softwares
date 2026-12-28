: "${PROBE_DIR:?run through iso.sh}"
. $PROBE_DIR/scenarios/setup-apps.sh
run io.nativefy.Missing dump
run - dump
run io.nativefy.Probe Cancel
run io.nativefy.Probe dump
