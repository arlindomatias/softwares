: "${PROBE_DIR:?run through iso.sh}"
# PROBE_ARG=close or PROBE_ARG=lost
. $PROBE_DIR/scenarios/setup-apps.sh
/usr/bin/python3 life.py $PROBE_ARG 2>&1 | grep -v Gdk
