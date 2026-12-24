#!/usr/bin/env bash
# Builds the Debian package into release/deb.
# It needs Node 24, dpkg-dev and desktop-file-utils. Run `npm install` first.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
name=paper-atlas
version="$(node -p 'require("./package.json").version')"
out="$root/release/deb"
tree="$out/tree"

npm run package

rm -rf "$tree"
lib="$tree/usr/lib/$name"
doc="$tree/usr/share/doc/$name"
install -d "$tree/DEBIAN" "$tree/usr/bin" "$doc"
# Not stripped: that would damage the program inside the Node executable.
install -Dm755 release/$name "$lib/$name"
ln -s "../lib/$name/$name" "$tree/usr/bin/$name"
install -Dm644 packaging/$name.desktop "$tree/usr/share/applications/$name.desktop"
desktop-file-validate "$tree/usr/share/applications/$name.desktop"
install -Dm644 $name.svg "$tree/usr/share/icons/hicolor/scalable/apps/$name.svg"

{
  echo "Paper Atlas"
  echo "https://github.com/arlindomatias/softwares"
  echo
  cat ../LICENSE
  echo
  echo "The licenses of the npm packages are beside this file."
  echo "The program includes Node.js: https://github.com/nodejs/node/blob/$(node -v)/LICENSE"
} > "$doc/copyright"
npm ls --omit=dev --all --parseable | tail -n +2 | sort -u | while read -r dir; do
  for file in "$dir"/LICENSE*; do
    [ -f "$file" ] || continue
    printf '\n==== %s ====\n\n' "${dir##*/node_modules/}"
    cat "$file"
  done
done | gzip -9n > "$doc/THIRD-PARTY.txt.gz"
printf '%s (%s) stable; urgency=medium\n\n  * See the project page for changes.\n\n -- %s  %s\n' \
  "$name" "$version" "arlindomatias <arlindomatias@users.noreply.github.com>" \
  "$(git log -1 --format=%cD 2>/dev/null || date -R)" | gzip -9n > "$doc/changelog.gz"
chmod -R u=rwX,go=rX "$tree"

# The linked libraries. `dpkg-shlibdeps` wants a source package beside them.
mkdir -p "$out/debian"
printf 'Source: %s\n\nPackage: %s\nArchitecture: amd64\n' "$name" "$name" > "$out/debian/control"
linked="$(cd "$out" && dpkg-shlibdeps -O "$lib/$name" | sed -n 's/^shlibs:Depends=//p')"
cat > "$tree/DEBIAN/control" <<END
Package: $name
Version: $version
Architecture: amd64
Maintainer: arlindomatias <arlindomatias@users.noreply.github.com>
Installed-Size: $(du -sk --exclude=DEBIAN "$tree" | cut -f1)
Depends: $linked, xdg-utils
Section: science
Priority: optional
Homepage: https://github.com/arlindomatias/softwares
Description: Local library of scientific articles
 Keeps article data and PDFs in one file. It has search, folders, tags,
 citations, and BibTeX and RIS transfer. The interface opens in the browser.
END
file="$out/${name}_${version}_amd64.deb"
dpkg-deb --root-owner-group --build "$tree" "$file"
rm -rf "$tree" "$out/debian"
