#!/bin/sh
# Usage: iso.sh BASE_DIR gnome|kde SCENARIO. Runs SCENARIO in a private headless desktop.
# BASE_DIR must be a short scratch path. Unix socket paths are limited to 108 bytes.
set -eu
base=$(realpath "$1"); desk=$2; script=$(realpath "$3")
here=$(dirname "$(realpath "$0")")
root=$(mktemp -d "$base/$desk.XXXX")
mkdir -p "$root/home" "$root/config" "$root/data" "$root/cache" "$root/rt"
chmod 700 "$root/rt"
case $desk in gnome) cur=ubuntu:GNOME ;; kde) cur=KDE ;; *) exit 2 ;; esac
exec env -i PATH=/usr/bin:/bin LANG=C.UTF-8 \
  HOME="$root/home" XDG_CONFIG_HOME="$root/config" XDG_DATA_HOME="$root/data" \
  XDG_CACHE_HOME="$root/cache" XDG_RUNTIME_DIR="$root/rt" \
  XDG_CURRENT_DESKTOP="$cur" XDG_SESSION_TYPE=wayland KDE_SESSION_VERSION=6 \
  PYTHONDONTWRITEBYTECODE=1 PROBE_ARG="${PROBE_ARG:-}" PROBE_SIZE="${PROBE_SIZE:-1280x800}" PROBE_SCALE="${PROBE_SCALE:-1}" GSETTINGS_BACKEND=keyfile LIBGL_ALWAYS_SOFTWARE=1 QT_LOGGING_RULES="js.debug=true;kwin_scripting.debug=true" QT_FORCE_STDERR_LOGGING=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 \
  GNOME_SHELL_SESSION_MODE=${PROBE_MODE:-ubuntu} PROBE_MODE=${PROBE_MODE:-ubuntu} PROBE_DIR="$here" PROBE_PRE="${PROBE_PRE:-}" PROBE_SHELL_VERSION="${PROBE_SHELL_VERSION:-50}" \
  WAYLAND_DISPLAY=wayland-iso \
  timeout 300 /usr/bin/dbus-run-session -- /bin/sh "$here/inner.sh" "$desk" "$script"
