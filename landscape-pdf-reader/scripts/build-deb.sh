#!/usr/bin/env bash
# Builds the Ubuntu package into target/deb. Run it on Ubuntu 24.04, because a
# package from a newer system does not start there.
# It needs build-essential, curl, python3, desktop-file-utils and rustup.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
target="${CARGO_TARGET_DIR:-$root/target}"
name=landscape-pdf-reader
version="$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1)"
out="$target/deb"
tree="$out/tree"

[ -f vendor/pdfium/lib/libpdfium.so ] || scripts/fetch-pdfium.sh
cargo build --release --workspace --locked

rm -rf "$tree"
lib="$tree/usr/lib/$name"
doc="$tree/usr/share/doc/$name"
install -d "$tree/DEBIAN" "$tree/usr/bin" "$doc"
install -Dsm755 -t "$lib" "$target/release/reader-desktop" "$target/release/reader-pdf-worker"
install -m644 vendor/pdfium/lib/libpdfium.so "$lib"
ln -s "../lib/$name/reader-desktop" "$tree/usr/bin/$name"
install -Dm644 packaging/$name.desktop "$tree/usr/share/applications/$name.desktop"
desktop-file-validate "$tree/usr/share/applications/$name.desktop"
install -Dm644 landscape.svg "$tree/usr/share/icons/hicolor/scalable/apps/$name.svg"

{
  echo "Landscape PDF Reader"
  echo "https://github.com/arlindomatias/softwares"
  echo
  cat ../LICENSE
  echo
  echo "The licenses of PDFium, of the fonts and of the Rust crates are beside this file."
} > "$doc/copyright"
install -Dm644 vendor/pdfium/LICENSE "$doc/pdfium/LICENSE"
install -m644 -t "$doc/pdfium" vendor/pdfium/licenses/*
install -Dm644 -t "$doc/fonts" crates/reader-desktop/fonts/LICENSE-*.txt
python3 packaging/licenses.py | gzip -9n > "$doc/THIRD-PARTY.txt.gz"
printf '%s (%s) stable; urgency=medium\n\n  * See the project page for changes.\n\n -- %s  %s\n' \
  "$name" "$version" "arlindomatias <arlindomatias@users.noreply.github.com>" \
  "$(git log -1 --format=%cD 2>/dev/null || date -R)" | gzip -9n > "$doc/changelog.gz"
chmod -R u=rwX,go=rX "$tree"

# The linked libraries. `dpkg-shlibdeps` wants a source package beside them.
mkdir -p "$out/debian"
printf 'Source: %s\n\nPackage: %s\nArchitecture: amd64\n' "$name" "$name" > "$out/debian/control"
linked="$(cd "$out" && dpkg-shlibdeps -O -l"$lib" "$lib"/* | sed -n 's/^shlibs:Depends=//p')"
# The program loads these when it starts, so nothing else names them. Translation
# and chat need the certificates.
loaded="ca-certificates, libdbus-1-3, libegl1, libfontconfig1, libwayland-client0, \
libwayland-egl1, libx11-6, \
libx11-xcb1, libxcb1, libxcursor1, libxi6, libxkbcommon-x11-0, libxkbcommon0"
cat > "$tree/DEBIAN/control" <<END
Package: $name
Version: $version
Architecture: amd64
Maintainer: arlindomatias <arlindomatias@users.noreply.github.com>
Installed-Size: $(du -sk --exclude=DEBIAN "$tree" | cut -f1)
Depends: $linked, $loaded
Recommends: libvulkan1, mesa-vulkan-drivers, xdg-desktop-portal, zenity
Suggests: gnome-keyring
Section: text
Priority: optional
Homepage: https://github.com/arlindomatias/softwares
Description: PDF reader with two windows
 One window shows the page. The other is the Control Panel with chapters,
 search, notes, translation and chat. Reading works offline, and the PDF is
 never changed.
END
file="$out/${name}_${version}_amd64.deb"
dpkg-deb --root-owner-group --build "$tree" "$file"
