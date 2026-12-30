# Nativefy

A free Rust and Iced English proofreader for researchers and general writers. It is at an early stage.

**[Read the central plan](PLANNING.md)** · [Release sequence](ROADMAP.md) · [Task checklist](docs/DEVELOPMENT_PLAN.md) · [Agent guide](AGENTS.md)

## Status

- Released: [0.2.0](https://github.com/arlindomatias/softwares/releases/tag/nativefy-v0.2.0). See the [release notes](docs/RELEASE_NOTES.md).
- It adds review controls, find and replace, shortcut changes, the tray, the shortcut menu and Replace original. These are NAT-014 to NAT-018.
- Done, not released: the logout warning, [language packs](docs/RESOURCES.md), [Quick Import](docs/DOCUMENT_HANDLING.md#quick-import-as-implemented) and [Word files](docs/DOCUMENT_HANDLING.md#word-files-as-implemented). No pack is published yet.
- Next: a check of edited files in Microsoft Word, [NAT-024](docs/DEVELOPMENT_PLAN.md#nat-024--implement-docx-preservation). The [next release](ROADMAP.md#next-release) waits for it.
- Open checks are listed under [NAT-016 to NAT-018](docs/DEVELOPMENT_PLAN.md#nat-016--implement-resident-lifecycle).
- 0.1.0 refuses a settings file that uses the newer choices.

## What it does

The current build is a plain editor for one TXT, Markdown or Word file. It can also import the text of OpenDocument and TeX files. This is newer than the 0.2.0 package. It checks the text while you type, offline. Findings are underlined and listed. You accept one replacement at a time.

Quick Review is a second view for outside text. It is a temporary buffer in memory. It is never saved. The text stays on this computer. Ctrl+Alt+A opens it from other programs, once turned on in settings.

- UTF-8 only, up to 1 MiB.
- New Ctrl+N, Open Ctrl+O, Import Ctrl+U, Save Ctrl+S, Save As Ctrl+Shift+S, close Ctrl+W, quit Ctrl+Q, undo Ctrl+Z, redo Ctrl+Y or Ctrl+Shift+Z.
- Import shows the text of a DOCX, ODT, TeX, Markdown or TXT file as a copy. [The original is never changed](docs/DOCUMENT_HANDLING.md#quick-import-as-implemented). Open does the same for OpenDocument files.
- Open corrects the words of a DOCX in place. [Formatting, citations, comments and tracked changes stay](docs/DOCUMENT_HANDLING.md#word-files-as-implemented). It was not tried in Microsoft Word yet.
- Each save that changes a file first copies it to `name.backup-N.ext`. The ten newest are kept for each file.
- Check all F7, pause or resume Shift+F7.
- Review and settings keys are listed below.
- Checking is local. It starts 400 ms after you stop typing.
- Strict Offline Mode is on by default.
- The Packs page of the settings can look for language packs and new versions. This happens only when you press its button. None is published yet.
- Theme, English variant, delay and reopening are settings.
- Most findings are labelled Probable. You decide on each.
- Fix all covers four proven rules and your own substitutions. It shows a preview first.
- Autocorrect is off by default. It applies only your substitutions.
- The checker runs in a second process. It ends after five idle minutes, or when the window closes.
- An ignore lasts until the document closes. Words, rules and substitutions persist.
- No screen-reader support. Iced 0.14 has none.
- Unsaved text lives in memory only. There is no autosave. Killing the program loses it.
- A logout warns about unsaved text on GNOME and Plasma. This is newer than the 0.2.0 package and comes with the next release. Without an answer GNOME goes on after 60 seconds and Plasma after about two minutes. The text is lost then.

[Save rules and limits](docs/DOCUMENT_HANDLING.md#txt-and-markdown-as-implemented).

## Review keys

| Key | Action |
|---|---|
| F8, Shift+F8 | Next or previous issue |
| Ctrl+1 to Ctrl+5 | Accept that replacement |
| Ctrl+I | Ignore the issue |
| Ctrl+Shift+I | Ignore every issue like it in this document |
| Ctrl+Shift+T | Turn off its rule |
| Ctrl+Shift+A | Preview Fix all, then apply it |
| Ctrl+Shift+F | Show all kinds of issue again |
| Ctrl+Shift+L | Add a substitution |
| Ctrl+K | Add the word to your dictionary |
| Esc | Close the popup, then settings, then the selection |
| F9 | Show or hide the review panel |
| Ctrl+, | Show or hide settings |

## Find and view keys

| Key | Action |
|---|---|
| Ctrl+F, Ctrl+H | Find, or find and replace |
| F3, Shift+F3 | Next or previous match |
| Enter | Next match, or replace this one |
| Ctrl+Shift+H | Preview Replace all, then apply it |
| Ctrl+J, Ctrl+M | Match case, regular expression |
| Ctrl+=, Ctrl+-, Ctrl+0 | Zoom in, out or back to normal |
| F10, F11 | Focus mode, full screen |
| Menu or right click | Edit menu |

`${1}` in the new text stands for the first group. Replace also changes code and markup.

Settings, Shortcuts lets you change these keys. Select one, press Ctrl+Shift+K, then the new key. Copy, cut, paste, select all, Escape and Ctrl+1 to Ctrl+5 stay fixed.

## Quick Review keys

| Key | Action |
|---|---|
| Ctrl+B | Switch between the editor and Quick Review |
| Ctrl+Shift+B | Check the current selection |
| Ctrl+Shift+V | Analyze clipboard |
| Ctrl+Shift+C | Copy corrected text |
| Ctrl+Shift+E | Replace original |
| Ctrl+Shift+X | Discard Quick Review |
| Ctrl+D | Discard, when a prompt asks |

On GNOME the clipboard can empty when the window closes. Paste the copied text before closing.

## Tray

Ctrl+W closes the window. Nativefy then stays in the tray. Ctrl+Q ends it.

- Click the icon, or start Nativefy again, to get the window back.
- The menu also analyzes the clipboard, opens a file, changes the English variant and pauses the global shortcut.
- Unsaved text is asked about first. Keep for later holds it in memory and minimizes the window.
- Without a tray, closing minimizes the window. GNOME needs an extension for the tray.
- Nothing starts at login.
- Ctrl+Shift+W in settings turns this off.

## Global shortcut

Select text in another program and press Ctrl+Alt+A. Nativefy must be running. It may be minimized or in the tray. Its window comes forward with a menu.

| Key | Action |
|---|---|
| 1 or Enter | Analyze the selection |
| 2 | Fix spelling, one issue at a time |
| 3 | Fix grammar, one issue at a time |
| 4 | Analyze the clipboard instead |
| 5 | Only open Nativefy |
| 6 | Never read from this program |
| Esc | Close the menu |

Ctrl+Shift+E then writes the text back. This works in GNOME Text Editor, Kate and KWrite. Kate and KWrite need accessibility turned on in the desktop. Undo there takes two steps. For [other programs](docs/PLATFORM_INTEGRATION.md#tested-matrix), copy the corrected text and paste it yourself.

If the text there changed meanwhile, nothing is written. Password fields and password managers are never read.

- It is off by default. Turn it on in settings.
- The desktop then asks for your permission.
- It needs an installed [desktop file](packaging/README.md).
- A second launch uses the running program.

## Settings keys

These work while settings are shown.

| Key | Action |
|---|---|
| Ctrl+T | Next theme |
| Ctrl+E | Other English variant |
| Ctrl+L | Next delay |
| Ctrl+Shift+O | Reopen the last saved file, on or off |
| Ctrl+G | Next rigor level |
| Ctrl+Shift+Y | Autocorrect, on or off |
| F4 | Next page: general, view, dictionary, substitutions, rules, shortcuts, exclusions, background |
| F2, Shift+F2 | Next or previous entry of the page |
| Ctrl+Shift+K | Remove, switch or change the selected entry |
| Ctrl+Shift+G | Global shortcut, on or off |
| Ctrl+Shift+W | Keep running in the tray, on or off |
| Ctrl+Shift+P | Power saving, on or off |
| Ctrl+Shift+M | When the checker leaves memory |
| Ctrl+Shift+N | Strict Offline Mode, on or off |
| Ctrl+Shift+D | Diagnostics, on or off |
| Ctrl+Shift+R | Save the diagnostic report |

## Prerequisites

Only Ubuntu 26.04 x86_64 on Wayland has been tried. KDE Plasma was used in a real session. GNOME ran only in isolated test sessions.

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

## Package

```sh
scripts/build-deb.sh
```

It writes `target/package/deb/nativefy_0.2.0_amd64.deb`. See the [release notes](docs/RELEASE_NOTES.md).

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
| `crates/nativefy-engine` | Harper adapter and incremental scheduler. [License audit](docs/HARPER_AUDIT.md). |
| `crates/nativefy-documents` | TXT, Markdown and Word files, safe saving, source projection and text import. |
| `crates/nativefy-documents-probe` | NAT-005 experiment on DOCX, ODT and TeX. Not shipped. |
| `crates/nativefy-gui` | Iced window. Builds the `nativefy` binary. |
| `crates/nativefy-platform` | Single instance, global shortcut, window activation, tray and fields of other programs. |
| `crates/nativefy-settings` | Preferences and personal terms. The window reads and changes them. |

Original code is MIT licensed. See the repository [LICENSE](../LICENSE). The package carries the third-party notices. Do not distribute the binary without them.
