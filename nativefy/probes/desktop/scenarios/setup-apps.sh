: "${PROBE_DIR:?run through iso.sh}"
mkdir -p $XDG_DATA_HOME/applications
for n in Probe Other; do printf '[Desktop Entry]\nType=Application\nName=Nativefy %s\nExec=/bin/true\n' $n > $XDG_DATA_HOME/applications/io.nativefy.$n.desktop; done
cd $PROBE_DIR
case $XDG_CURRENT_DESKTOP in KDE) ok=OK ;; *) ok=Add ;; esac
run(){ echo "--- $1 / $2"; /usr/bin/python3 shortcuts.py $1 "$2" 2>&1 | grep -v -e '^ ' -e '^Gdk'; }
