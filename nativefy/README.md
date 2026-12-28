# Nativefy

A free Rust and Iced English proofreader for researchers and general writers. It is at an early stage.

**[Read the central plan](PLANNING.md)** · [Release sequence](ROADMAP.md) · [Task checklist](docs/DEVELOPMENT_PLAN.md) · [Agent guide](AGENTS.md)

The current build opens one window with an empty text editor. It follows the system light or dark theme. It does not check text, open files or save.

## Prerequisites

Only Ubuntu 26.04 x86_64 with KDE Plasma on Wayland has been tried.

- `rustup`. It installs Rust 1.100.1 from `rust-toolchain.toml`.
- A C linker: `sudo apt install build-essential`.
- Internet access for the first build, to download the toolchain and crates.

The run needs a Wayland or X11 session and system fonts. [Dependency evidence](docs/DEPENDENCIES.md#iced) lists the libraries.

## Build and run

Run these from this folder.

```sh
cargo build --workspace --release --locked
./target/release/nativefy
```

## Check

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
cargo build --workspace --release
```

## Supported features

Nativefy defines no Cargo features of its own. The Iced features are fixed in the workspace `Cargo.toml`.

| Crate | Role |
|---|---|
| `crates/nativefy-core` | Shared types. No GUI, file format or network code. |
| `crates/nativefy-engine` | Harper audit surface. Not used by the window yet. [Not cleared to ship](docs/HARPER_AUDIT.md). |
| `crates/nativefy-documents-probe` | NAT-005 experiment on DOCX, ODT and TeX. Not shipped. |
| `crates/nativefy-gui` | Iced window. Builds the `nativefy` binary. |
| `crates/nativefy-settings` | Preferences and personal terms. Not used by the window yet. |

Original code is MIT licensed. See the repository [LICENSE](../LICENSE). Third-party notices are still required before distributing a binary.
