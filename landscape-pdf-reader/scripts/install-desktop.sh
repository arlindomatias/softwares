#!/usr/bin/env bash
# Adds the reader and its icon to the application menu of the user.
# Run it after `cargo build --release --workspace`.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"

install -Dm644 "$root/landscape-suave.svg" \
  "$data/icons/hicolor/scalable/apps/landscape-pdf-reader.svg"
mkdir -p "$data/applications"
cat > "$data/applications/landscape-pdf-reader.desktop" <<END
[Desktop Entry]
Type=Application
Name=Landscape PDF Reader
Exec="$root/target/release/reader-desktop" %f
Icon=landscape-pdf-reader
Categories=Office;Viewer;
MimeType=application/pdf;
StartupNotify=true
StartupWMClass=landscape-pdf-reader
END
# Without this, a new icon can stay hidden behind an old cache.
gtk-update-icon-cache -qtf "$data/icons/hicolor" 2>/dev/null || true
# File managers read this list. It does not change the default program.
update-desktop-database -q "$data/applications" 2>/dev/null || true
echo "Installed in $data"
