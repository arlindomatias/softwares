#!/usr/bin/env bash
# Tests the key storage with a password store of its own, never the user's.
set -euo pipefail
cd "$(dirname "$0")/.."
cargo test -q -p reader-services --no-run
home=$(mktemp -d)
trap 'rm -rf "$home"' EXIT
export READER_PRIVATE_VAULT=1
CARGO_HOME=${CARGO_HOME:-$HOME/.cargo} RUSTUP_HOME=${RUSTUP_HOME:-$HOME/.rustup} \
HOME=$home XDG_DATA_HOME=$home/data XDG_CONFIG_HOME=$home/config \
XDG_CACHE_HOME=$home/cache XDG_RUNTIME_DIR=$home \
env -u DISPLAY -u WAYLAND_DISPLAY timeout 60 dbus-run-session -- bash -c '
  printf test | gnome-keyring-daemon --unlock --components=secrets >/dev/null
  cargo test -q -p reader-services the_system_store -- --ignored'
