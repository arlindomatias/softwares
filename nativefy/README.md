# Nativefy

A free Rust and Iced English proofreader for researchers and general writers. It is at an early stage.

**[Read the central plan](PLANNING.md)** · [Release sequence](ROADMAP.md) · [Task checklist](docs/DEVELOPMENT_PLAN.md) · [Agent guide](AGENTS.md)

The current build is a plain editor for one TXT or Markdown file. It follows the system light or dark theme. It checks the text while you type. It shows only a count of possible issues. Underlines and corrections come next.

- UTF-8 only, up to 1 MiB.
- New Ctrl+N, Open Ctrl+O, Save Ctrl+S, Save As Ctrl+Shift+S, undo Ctrl+Z, redo Ctrl+Y or Ctrl+Shift+Z.
- Each save that changes a file first copies it to `name.backup-N.ext`. The ten newest are kept for each file.
- Check all F7, pause or resume Shift+F7.
- Checking is local. It starts 400 ms after you stop typing.
- Dialect and personal terms are read at start. No setting changes them yet.
- Unsaved text lives in memory only. There is no autosave. Logging out or killing the program loses it.

[Save rules and limits](docs/DOCUMENT_HANDLING.md#txt-and-markdown-as-implemented).

## Prerequisites

Only Ubuntu 26.04 x86_64 with KDE Plasma on Wayland has been tried.

- `rustup`. It installs Rust 1.100.1 from `rust-toolchain.toml`.
- A C linker: `sudo apt install build-essential`.
- Internet access for the first build, to download the toolchain and crates.

The run needs a Wayland or X11 session and system fonts. File dialogs need the XDG desktop portal or zenity. [Dependency evidence](docs/DEPENDENCIES.md#iced) lists the libraries.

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
| `crates/nativefy-engine` | Harper adapter and incremental scheduler. [Not cleared to ship](docs/HARPER_AUDIT.md). |
| `crates/nativefy-documents` | TXT and Markdown reading, safe saving and source projection. |
| `crates/nativefy-documents-probe` | NAT-005 experiment on DOCX, ODT and TeX. Not shipped. |
| `crates/nativefy-gui` | Iced window. Builds the `nativefy` binary. |
| `crates/nativefy-settings` | Preferences and personal terms. The window reads them at start. |

Original code is MIT licensed. See the repository [LICENSE](../LICENSE). Third-party notices are still required before distributing a binary.
