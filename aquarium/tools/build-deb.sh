#!/usr/bin/env bash
# Builds dist/aquarium_<version>_amd64.deb from dist/Aquarium: `tools/build-deb.sh 2026.12.30`.
# Run it in the Python environment that built the executable.
# It needs desktop-file-utils.
set -euo pipefail

cd "$(dirname "$0")/.."
name=aquarium
version="$1"
out="$PWD/build/deb"
tree="$out/tree"

rm -rf "$out"
doc="$tree/usr/share/doc/$name"
install -d "$tree/DEBIAN" "$doc"
# Not stripped: that would cut off the game, which follows the loader in the same file.
install -Dm755 dist/Aquarium "$tree/usr/bin/$name"
install -Dm644 packaging/$name.desktop "$tree/usr/share/applications/$name.desktop"
desktop-file-validate "$tree/usr/share/applications/$name.desktop"
python tools/icon.py "$out/$name.png"
install -Dm644 "$out/$name.png" "$tree/usr/share/icons/hicolor/256x256/apps/$name.png"

{
  echo "Aquarium"
  echo "https://github.com/arlindomatias/softwares"
  echo
  cat ../LICENSE
  echo
  echo "The program includes Python, NumPy, pygame-ce, SDL and the PyInstaller loader."
  echo "pygame-ce has the license LGPL 2.1: /usr/share/common-licenses/LGPL-2.1"
  echo "Its source: https://github.com/pygame-community/pygame-ce"
  echo "The other licenses are beside this file."
} > "$doc/copyright"
python - <<'END' | gzip -9n > "$doc/THIRD-PARTY.txt.gz"
import sysconfig
from importlib.metadata import files
from pathlib import Path

found = [("Python", Path(sysconfig.get_path("stdlib"), "LICENSE.txt"))]
for name in ("numpy", "pyinstaller"):
    found += [(name, f.locate()) for f in files(name) if f.name in ("LICENSE.txt", "COPYING.txt")]
for name, path in found:
    print(f"\n==== {name} ====\n\n{path.read_text(encoding='utf-8')}")
END
printf '%s (%s) stable; urgency=medium\n\n  * See the project page for changes.\n\n -- %s  %s\n' \
  "$name" "$version" "arlindomatias <arlindomatias@users.noreply.github.com>" \
  "$(git log -1 --format=%cD)" | gzip -9n > "$doc/changelog.gz"
chmod -R u=rwX,go=rX "$tree"

# The bundled libraries come from this system and need its glibc or a newer one.
glibc="$(getconf GNU_LIBC_VERSION | cut -d' ' -f2)"
# SDL loads these when it starts.
loaded="libasound2t64 | libasound2, libegl1, libgl1, libpulse0, libwayland-client0, \
libwayland-cursor0, libwayland-egl1, libx11-6, libxcursor1, libxext6, libxfixes3, libxi6, \
libxkbcommon0, libxrandr2, libxss1"
cat > "$tree/DEBIAN/control" <<END
Package: $name
Version: $version
Architecture: amd64
Maintainer: arlindomatias <arlindomatias@users.noreply.github.com>
Installed-Size: $(du -sk --exclude=DEBIAN "$tree" | cut -f1)
Depends: libc6 (>= $glibc), zlib1g, $loaded
Recommends: libdecor-0-0
Suggests: ffmpeg, pipewire-bin
Section: games
Priority: optional
Homepage: https://github.com/arlindomatias/softwares
Description: Realistic aquarium simulation
 A freshwater tank with a land section and a saltwater tank. Feed the fish,
 clean the glass, change the water and buy animals in the shop.
END
dpkg-deb --root-owner-group --build "$tree" "dist/${name}_${version}_amd64.deb"
rm -rf "$out"
