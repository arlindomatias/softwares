# Installs the probe extension into the private HOME before GNOME Shell starts.
d=$XDG_DATA_HOME/gnome-shell/extensions/probe@nativefy.invalid
mkdir -p $d; cp $PROBE_DIR/gnome-ext/extension.js $d/
printf '{"uuid":"probe@nativefy.invalid","name":"Nativefy probe","description":"Throwaway","shell-version":["%s"]}\n' "${PROBE_SHELL_VERSION:-50}" > $d/metadata.json
gsettings set org.gnome.shell enabled-extensions "['probe@nativefy.invalid']"
