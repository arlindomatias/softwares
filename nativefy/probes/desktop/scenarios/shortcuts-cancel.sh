: "${PROBE_DIR:?run through iso.sh}"
. $PROBE_DIR/scenarios/setup-apps.sh
run io.nativefy.Probe close
echo "dialog still open:"; /usr/bin/python3 -c 'import a11y; a11y.dump()' | grep -c -E "Global Shortcuts Requested|Add Keyboard Shortcuts"
