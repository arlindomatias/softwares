#!/usr/bin/env bash
# Downloads the pinned PDFium build into vendor/pdfium.
# The build number must match the pdfium_XXXX feature used by reader-pdf.
set -euo pipefail

BUILD=8179
SHA256=b4766a6bf2856efbcc6c3cc7d6ae9022bdc6bb36ddc1acdd92d1f1873f773f4b
URL="https://github.com/bblanchon/pdfium-binaries/releases/download/chromium/$BUILD/pdfium-linux-x64.tgz"

root="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

curl -fsSL "$URL" -o "$tmp/pdfium.tgz"
echo "$SHA256  $tmp/pdfium.tgz" | sha256sum -c --quiet
mkdir -p "$root/vendor/pdfium"
tar xzf "$tmp/pdfium.tgz" -C "$root/vendor/pdfium"
echo "PDFium $BUILD installed in vendor/pdfium"
