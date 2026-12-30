#!/usr/bin/env bash
# Builds the Ubuntu package into target/deb. The package needs the Ubuntu release
# it was built on, or a newer one.
# It needs build-essential, python3, desktop-file-utils and rustup.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
target="${CARGO_TARGET_DIR:-$root/target}/package"
name=nativefy
version="$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1)"
out="$target/deb"
tree="$out/tree"

# Keeps the folders of this computer out of the program.
RUSTFLAGS="--remap-path-prefix=$root=nativefy --remap-path-prefix=$HOME=build" \
  CARGO_TARGET_DIR="$target" cargo build --release -p nativefy-gui --locked

rm -rf "$tree"
doc="$tree/usr/share/doc/$name"
install -d "$tree/DEBIAN" "$doc"
install -Dsm755 "$target/release/$name" "$tree/usr/bin/$name"
if grep -qaF "$HOME" "$tree/usr/bin/$name"; then
  echo "The program names the folder $HOME." >&2
  exit 1
fi
install -Dm644 packaging/$name.desktop "$tree/usr/share/applications/$name.desktop"
desktop-file-validate "$tree/usr/share/applications/$name.desktop"
install -Dm644 $name.svg "$tree/usr/share/icons/hicolor/scalable/apps/$name.svg"

{
  echo "Nativefy"
  echo "https://github.com/arlindomatias/softwares"
  echo
  cat ../LICENSE
  echo
  echo "The program also contains the parts below, each under its own license."
  echo
  echo "Rust crates, Harper included: THIRD-PARTY.txt.gz"
  echo "English word list: dictionary.txt"
  echo "Rust standard library: rust-library.html.gz"
  echo "SQLite: public domain"
} > "$doc/copyright"
install -m644 packaging/notices/dictionary.txt "$doc"
python3 packaging/licenses.py | gzip -9n > "$doc/THIRD-PARTY.txt.gz"
gzip -9nc "$(rustc --print sysroot)/share/doc/rust/COPYRIGHT-library.html" > "$doc/rust-library.html.gz"
install -m644 docs/RELEASE_NOTES.md "$doc"
install -Dm644 packaging/demo.md "$doc/examples/demo.md"
printf '%s (%s) stable; urgency=medium\n\n  * See RELEASE_NOTES.md.\n\n -- %s  %s\n' \
  "$name" "$version" "arlindomatias <arlindomatias@users.noreply.github.com>" \
  "$(git log -1 --format=%cD)" | gzip -9n > "$doc/changelog.gz"
chmod -R u=rwX,go=rX "$tree"

# The linked libraries. `dpkg-shlibdeps` wants a source package beside them.
mkdir -p "$out/debian"
printf 'Source: %s\n\nPackage: %s\nArchitecture: amd64\n' "$name" "$name" > "$out/debian/control"
linked="$(cd "$out" && dpkg-shlibdeps -O tree/usr/bin/$name | sed -n 's/^shlibs:Depends=//p')"
# The program loads these while it runs, so nothing else names them.
loaded="libdbus-1-3, libwayland-client0, libx11-6, libx11-xcb1, libxcb1, libxcursor1, \
libxi6, libxkbcommon-x11-0, libxkbcommon0"
cat > "$tree/DEBIAN/control" <<END
Package: $name
Version: $version
Architecture: amd64
Maintainer: arlindomatias <arlindomatias@users.noreply.github.com>
Installed-Size: $(du -sk --exclude=DEBIAN "$tree" | cut -f1)
Depends: $linked, $loaded
Recommends: fonts-dejavu-core, xdg-desktop-portal, zenity
Section: text
Priority: optional
Homepage: https://github.com/arlindomatias/softwares
Description: offline English proofreader
 Nativefy checks American and British English in TXT, Markdown and Word files
 while you type. You accept one correction at a time. The text stays on this
 computer, and each save keeps a backup.
END
file="$out/${name}_${version}_amd64.deb"
dpkg-deb --root-owner-group --build "$tree" "$file"
