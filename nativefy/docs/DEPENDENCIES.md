# Dependency decisions and evidence

[Plan](../PLANNING.md) · Review before NAT-002 and again at packaging.

Nativefy's original work must remain MIT. Keep the actual license and attribution of each incorporated component. A permissive engine license alone cannot establish redistribution rights for its dictionary, corpus, weights, fonts or transitive dependencies.

## What the public sources establish

| Evidence inspected | Consequence for implementation | Proof still required |
|---|---|---|
| Harper [core manifest](https://github.com/Automattic/harper/blob/master/harper-core/Cargo.toml) and [license](https://github.com/Automattic/harper/blob/master/LICENSE) declare Apache-2.0 | Prefer harper-core behind an adapter. Include applicable license, attribution, modification and NOTICE material. | Pin a released version, trace embedded lexicon provenance and confirm both dialects with real fixtures. |
| Harper [library](https://github.com/Automattic/harper/blob/master/harper-core/src/lib.rs) uses character spans. Its [span implementation](https://github.com/Automattic/harper/blob/master/harper-core/src/span.rs) uses exclusive ends. | Convert scalar positions explicitly before slicing Rust UTF-8 strings. | Test every input adapter including Markdown and normalized line endings. |
| Iced [manifest](https://github.com/iced-rs/iced/blob/master/Cargo.toml) declares MIT and lists CPU and GPU rendering options. Its [editor](https://github.com/iced-rs/iced/blob/master/widget/src/text_editor.rs) exposes highlighting, wrapping and cursor operations. | Prototype the stock editor first. Keep annotations independent of text layout. | Measure actual selected release, underline hit testing, IME, accessibility and idle memory. |
| The [GlobalShortcuts portal interface](https://github.com/flatpak/xdg-desktop-portal/blob/main/data/org.freedesktop.portal.GlobalShortcuts.xml) defines sessions, binding and activation. | Use capability discovery per desktop. | Selection access, placement and writing require separate tests. |
| Microsoft documents [paragraphs and runs](https://learn.microsoft.com/en-us/office/open-xml/word/structure-of-a-wordprocessingml-document). OASIS defines [ODF packages](https://docs.oasis-open.org/office/OpenDocument/v1.3/os/part2-packages/OpenDocument-v1.3-os-part2-packages.html). | Preserve package parts and edit only mapped text nodes. | Verify both package invariants and interoperability in real editors. |

Upstream branches move. These observations are design inputs. Record tag, commit, checksum, date and feature selection at adoption. No compile, platform support, redistribution clearance or benchmark follows from source inspection alone.

## Iced

Adopted on 2026-12-28 for NAT-001. Version `=0.14.0`, the latest stable release on crates.io that day. License MIT. `Cargo.lock` holds the exact versions of its component crates. Purpose: window, widgets and CPU rendering in pure Rust.

Default features are off.

| Feature | Why |
|---|---|
| `tiny-skia` | CPU renderer for modest hardware |
| `wayland`, `x11` | Both Linux session types |
| `linux-theme-detection` | Follow the system theme through the desktop portal |
| `thread-pool` | Runs Iced background streams. Without it Iced uses a null executor |
| `image-without-codecs` | Shows the logo from raw pixels. No image decoder is built |

The logo feature builds `image`, `moxcms`, `pxfm`, `byteorder-lite`, `kamadak-exif` and `mutate_once`. Their licenses are permissive. `Cargo.lock` also lists `wgpu`, which is not built.

Alternatives considered:

- Default features, or adding `wgpu`. This adds a GPU renderer with CPU fallback. A trial release build was 22,398,800 bytes. NAT-003 compared renderers and recommends tiny-skia. See [EDITOR_LAYOUT.md](EDITOR_LAYOUT.md).
- Other GUI toolkits were not evaluated. Iced is the planned stack.

Binary size: 14,556,720 bytes for the default release profile. It is 10,088,880 bytes after `strip`. The `wgpu` trial used the same profile, unstripped. No speed or memory benchmark was run.

Native requirements, observed on Ubuntu 26.04.1:

- The binary links only `libc`, `libm` and `libgcc_s`.
- On Wayland it loaded `libwayland-client0`, `libxkbcommon0`, `libx11-6`, `libx11-xcb1` and their dependencies at run time.
- The build uses `dlopen` for Wayland, so no `-dev` package should be needed. This machine has them installed. A clean system was not tried.
- X11 was not run. It may need further libraries.
- Text uses system fonts. None are bundled.
- Theme detection needs the XDG desktop portal on the session bus.

The Linux dependency tree has no HTTP or TLS client crate. License expressions of locked Linux crates are permissive or offer a permissive choice. See [notices and advisories](#notices-and-advisories).

Development only, added for the NAT-003 prototype: the `advanced` feature for a custom widget, and `iced_test` `=0.14.0` for headless tests. `iced_test` is MIT. Neither is built into the shipped binary. Licenses of its transitive crates are not yet reviewed.

## Settings storage

Adopted on 2026-12-28 for NAT-007. Each was the latest stable release on crates.io that day. All are pinned in `crates/nativefy-settings/Cargo.toml`.

| Crate | Version | License | Purpose |
|---|---|---|---|
| `rusqlite` | 0.44.0 | MIT | SQLite for personal terms. Only the `bundled` feature. |
| `libsqlite3-sys` | 0.41.0 | MIT | Pulled by `rusqlite`. Compiles SQLite 3.55.0, which is public domain. |
| `toml` | 1.2.3 | MIT or Apache-2.0 | Preferences file. |
| `serde` | 1.0.230 | MIT or Apache-2.0 | Typed preferences. Already locked through Iced. |
| `tempfile` | 3.27.0 | MIT or Apache-2.0 | Private sibling file for atomic replacement. Already locked through Iced. |

Alternatives considered:

- System SQLite. It needs `libsqlite3-dev` to build and adds a runtime package. Its version would vary.
- `redb`. Pure Rust, but the plan names SQLite.
- `rusqlite_migration`. One `user_version` loop is enough.
- `directories`, `etcetera` or `xdg`. Two XDG variables need a few lines of `std`. Windows paths are left to NAT-032.
- `toml_edit`. Preserving hand-written comments is not required. Saving drops them.

Native requirements: a C compiler at build time. `build-essential` already provides one. No new runtime library is expected.

No HTTP or TLS client crate is in the Linux tree. See [notices and advisories](#notices-and-advisories).

Cost: a stripped release program calling the whole API was 2,802,976 bytes. An empty program was 337,200 bytes. The difference is about 2.5 MB, mostly SQLite. No speed or memory benchmark was run.

## Notices and advisories

Reviewed on 2026-12-29 for NAT-013. 298 crates are linked into the Linux program.

- Each one has a license text in the package. No GPL, LGPL or AGPL text applies.
- `cssparser` and `dtoa-short` are MPL-2.0 and unchanged. The package says where their source is.
- The versions were compared with the RustSec database of that day.
- `zip` 8.6.0 has eight open advisories. Only the Weirpack files of Harper use it. Nativefy never opens them. No trace of it was found in the program.
- `paste`, `ttf-parser`, `zbus_names`, `zvariant` and `zvariant_derive` are listed as unmaintained.
- No other linked version is affected.

Checked again on 2026-12-29 for 0.2.0, against OSV with every locked version.

- `zbus` moved to 5.19.2 and `zvariant` to 5.15.2. They fix RUSTSEC-2026-0740 and RUSTSEC-2026-0741, published that day. A peer on the bus could end the connection or use up memory.
- `lru` 0.16.4 is locked with an advisory, RUSTSEC-2026-0253. It is not compiled into the Linux program.
- The rest is unchanged.

Checked again on 2026-12-30 for 0.3.0, against OSV with all 522 locked versions.

- `zip` 9.10.1, which opens Word and OpenDocument files, has no advisory.
- The older `zip` 8.6.0 of Harper has more advisories than before. Nativefy still never opens Weirpack files.
- The rest is unchanged.

## Regular expressions (NAT-015)

`regex` `=1.13.2` is now a direct dependency of the window. License: MIT or Apache-2.0.

- Reason: Find needs patterns that cannot hang on a bad input.
- Cost: no new crate. Harper already linked this version.
- Limit: no lookaround and no back references.

## Harper

Audited on 2026-12-28 for NAT-002. `harper-core =3.2.0` with default features off. Apache-2.0.

Cleared with conditions. The published `harper-brill` embeds models trained on CC BY-NC-SA treebanks. `third_party/harper-brill` replaces it without any model. The dictionary appears to derive from SCOWL and needs its notices.

See the [full audit](HARPER_AUDIT.md) for inventory, coverage, costs and alternatives.

NAT-008 added these to `crates/nativefy-engine`. All were already locked, so no new crate is built.

| Crate | Version | License | Purpose |
|---|---|---|---|
| `icu_normalizer` | 2.4.0 | Unicode-3.0 | NFC before Harper. |
| `unicode-segmentation` | 1.14.0 | MIT or Apache-2.0 | Map NFC offsets back to graphemes. |
| `libc` | 0.2.192 | MIT or Apache-2.0 | `malloc_trim`. Linux with glibc only. One `unsafe` call. |
| `proptest` | 1.12.0 | MIT or Apache-2.0 | Tests only. |

## Core contracts

Adopted on 2026-12-28 for NAT-006. Each was the latest release on crates.io that day. Pinned in `crates/nativefy-core/Cargo.toml`.

| Crate | Version | License | Purpose |
|---|---|---|---|
| `unicode-segmentation` | 1.14.0 | MIT or Apache-2.0 | Grapheme boundaries. Already locked through Iced. |
| `proptest` | 1.12.0 | MIT or Apache-2.0 | Tests only. Default features off, only `std`. |

Alternatives considered:

- A rope such as `ropey`. Measurements in [ARCHITECTURE.md](ARCHITECTURE.md) show no need.
- `quickcheck`. `proptest` shrinks text and edit sequences without custom code.
- Hand written grapheme rules. They would drift from Unicode.

Native requirements: none. See [notices and advisories](#notices-and-advisories).

NAT-010 links the engine into the window. The release binary grew from 15,559,912 to 25,153,304 bytes. No external dependency was added. The Harper notices must ship with any distributed binary.

## Structured documents probe

Adopted on 2026-12-28 for the NAT-005 experiment. Since 2026-12-30 `crates/nativefy-documents` ships `zip` and `roxmltree` for Quick Import and Word files, NAT-023 and NAT-024. The window tests use `zip` too. It also uses `icu_normalizer` 2.4.0 for TeX accents, already linked through Harper. No crate was added to `Cargo.lock`. Each was the latest stable release on crates.io that day.

| Crate | Version | License | Purpose |
|---|---|---|---|
| `zip` | 9.10.1, released 2026-12-22 | MIT | Read packages and copy untouched entries without recompression. Only `deflate-flate2-zlib-rs`. |
| `roxmltree` | 0.21.3, released 2026-12-11 | MIT or Apache-2.0 | Read-only XML tree with source byte ranges. |
| `tempfile` | 3.27.0 | MIT or Apache-2.0 | Tests only. Already locked. |

Alternatives considered:

- `quick-xml` 0.43.0. A streaming reader and writer. The probe splices source bytes, so a tree with ranges is simpler.
- Writing the ZIP handling by hand. Too much hostile input surface.
- A hash crate for originals. Comparing bytes is enough.

Risks:

- `zip` releases often. It requires Rust 1.89. It also pulls `typed-path`, `zeroize` and `constant_time_eq`. `nix` is locked for macOS and BSD only.
- `zip` collapses duplicate names by default. The probe checks `has_duplicate_names`.
- `roxmltree` cannot write. Edits are byte splices and must be parsed again.
- `zlib-rs` 0.6.10 does the decompression in Rust. It uses the Zlib license.

Native requirements: none added at build or run time. No HTTP or TLS client crate is in the Linux tree. See [notices and advisories](#notices-and-advisories). A Word file with 895 KB of text was read in 0.01 s. The stripped program grew by 315 KB to 29.07 MB.

## Documents and file dialogs

Adopted on 2026-12-28 for NAT-009. Each was the latest stable release on crates.io that day.

| Crate | Version | License | Purpose |
|---|---|---|---|
| `pulldown-cmark` | 0.13.6 | MIT | Markdown events with source offsets. Default features off. |
| `rfd` | 0.18.0 | MIT | Open and Save As dialogs. Features `xdg-portal` and `wayland`. |
| `rustix` | 1.1.7 | Apache-2.0 with LLVM exception, Apache-2.0 or MIT | Access check, group and attributes, without unsafe code. Already locked. |
| `tempfile` | 3.27.0 | MIT or Apache-2.0 | Temporary file and no-overwrite rename. Already locked. |

`rfd` adds `pollster` 1.0.3 and `percent-encoding`. It loads `libdbus-1.so.3` at run time and asks the desktop portal. Without it, it runs `zenity`. Neither needs a `-dev` package. It has no network code. A failed dialog looks like a cancel, so Nativefy says both.

Alternatives considered:

- `ashpd` 0.14.3. It reports errors. It needs `zbus` 6 beside the `zbus` 5 already locked.
- `rfd` with GTK. It needs GTK development packages and links GTK.
- `comrak`. A tree with line and column positions. Byte offsets suit the contracts better.
- A hash of the loaded file. The bytes are at most 1 MiB, so they are kept.

pulldown-cmark misreads a lone CR. See [ARCHITECTURE.md](ARCHITECTURE.md#documents-and-source-projection).

See [notices and advisories](#notices-and-advisories). The release binary grew from 14,556,720 to 15,549,184 bytes with NAT-009. That includes bundled SQLite from the settings crate.

## Desktop platform

Adopted on 2026-12-29 for part of NAT-016 and NAT-017. All were already locked. They are pinned in `crates/nativefy-platform/Cargo.toml`. Linux only.

| Crate | Version | License | Purpose |
|---|---|---|---|
| `zbus` | 5.19.2 | MIT | Single instance and shortcut portal. Features match mundy. |
| `async-channel` | 2.5.0 | Apache-2.0 or MIT | Event stream for the window. |
| `futures-lite` | 2.7.0 | Apache-2.0 or MIT | Wait on several sources at once. |
| `rustix` | 1.1.7 | Apache-2.0 with LLVM exception, Apache-2.0 or MIT | Own user ID, without unsafe code. |
| `tempfile` | 3.27.0 | MIT or Apache-2.0 | Tests only. |

Alternatives considered:

- `ashpd`. It needs `zbus` 6 beside the locked `zbus` 5.
- A lock file and a unix socket. It needs its own protocol and cleanup.
- `global-hotkey`. It targets X11, not Wayland.

Native requirements: none at build time. A session bus at run time. The shortcut needs the desktop portal. Tests need `dbus-daemon`.

Cost: the stripped release example is 3,250,488 bytes. An empty program is 337,200 bytes. The window already links `zbus`, so its growth is smaller. That growth is not measured.

`blocking` is held at 1.6.2 in `Cargo.lock` (NAT-016). In 1.7.0 idle threads never end and wake twice each second. The cause is a changed condition in its `main_loop`. With 1.6.2 they end after half a second. `zbus` allows both. A test fails if the version changes. Read `main_loop` before allowing a newer one.

NAT-017 adds three direct dependencies for raising the window on GNOME. winit already locked all of them. No package was added.

| Crate | Version | License | Purpose |
|---|---|---|---|
| `wayland-client` | 0.31.15 | MIT | Speak over winit's Wayland connection. |
| `wayland-protocols` | 0.32.13 | MIT | The `xdg-activation` protocol. |
| `raw-window-handle` | 0.6.2 | MIT, Apache-2.0 or Zlib | Get that connection and the surface. |

- Changing winit or iced was considered. A patched copy costs more upkeep.
- A new window for each press was considered. GNOME may refuse its focus too.

NAT-018 adds no dependency. The accessibility bus is read with `zbus`.

- `atspi` was considered. Nine calls are needed here, so it would add more code than it saves.

NAT-016 adds no dependency. The tray uses `zbus`.

- `ksni` was considered for the tray. The protocol took about 500 lines here.

## Packs and downloads

Adopted on 2026-12-30 for NAT-019. Each was the latest stable release on crates.io that day, except `sha2`. Pinned in `crates/nativefy-resources/Cargo.toml`.

| Crate | Version | License | Purpose |
|---|---|---|---|
| `minisign-verify` | 0.3.2 | MIT | Check the signature of the catalog. No dependencies. |
| `sha2` | 0.10.9 | MIT or Apache-2.0 | Digest of each pack. Already linked through Harper. |
| `ureq` | 3.6.1 | MIT or Apache-2.0 | Blocking HTTPS client. Only the `rustls` feature. |
| `minisign` | 0.11.0 | MIT | Tests only. Signs made-up catalogs. |

`ureq` brings `rustls` 0.23.49, `aws-lc-rs` 1.20.0 and `webpki-roots` 1.0.12. `aws-lc-sys` compiles C code. Its terms are ISC, Apache-2.0, MIT and BSD-3-Clause. `webpki-roots` is CDLA-Permissive-2.0.

Alternatives considered:

- `reqwest`. It needs an async runtime, which nothing here uses.
- The `curl` program. It is not on every system, and cancelling it is harder.
- `ring` in place of `aws-lc-rs`. It is smaller, but `ureq` does not choose it by default.
- Only a checksum. It would come from the same place as the pack.

Limits:

- The certificates are compiled in. A company proxy with its own certificate will fail.
- Its notices are in the package. `packaging/licenses.py` collects them.

## Procurement checklist

1. Record purpose, alternatives, maintenance, native runtime requirements, feature flags, size and benchmark impact. Prefer Rust. Accept justified C/C++ dependencies. Avoid requiring Java, Node or Python on end-user systems.
2. Inventory direct, transitive, bundled and downloaded assets separately. Review SPDX expressions, exceptions, source attribution, rights to modify, generate derived indexes and redistribute. Keep notices with each release and pack. Check lockfile advisories and provenance.
3. If terms conflict or remain unclear, exclude that artifact. Evaluate another existing permissive engine behind the same contract if Harper fails. Do not silently drop US or UK coverage.
4. Evaluate Rust candidates for ZIP/XML streaming, Markdown parsing with offsets, SQLite, D-Bus portals and credential stores through small tests. Avoid committing to a crate until it passes its fixtures.
5. Candidate vocabulary sources include [MeSH](https://www.nlm.nih.gov/mesh/) and [Gene Ontology](https://geneontology.org/). Review each dataset and release separately. PubMed describes subject coverage. Indexing there conveys no license to redistribute articles or train models.

Reference specifications for implementation include [XDG directories](https://specifications.freedesktop.org/basedir/latest/), [Secret Service](https://specifications.freedesktop.org/secret-service/latest/), [Windows credentials](https://learn.microsoft.com/en-us/windows/win32/api/wincred/) and [Windows shortcut registration](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-registerhotkey).

## Network capability (NAT-012)

A test reads `Cargo.lock` and refuses known network client crates. Since NAT-019 `ureq` is the one exception. Some locked crates can open sockets. The test fixes who uses them.

| Crate | Used by | Why it is present |
|---|---|---|
| ureq, rustls | nativefy-resources | Catalog and packs, on request only |
| zbus | mundy, nativefy-platform | Session bus: color scheme, single instance, shortcut |
| async-io | zbus, mundy, async-process, async-signal | Socket readiness for that bus |
| async-process | zbus | Process transports of that bus |
| tokio | js-sys | WebAssembly only. Not built for Linux. |

NAT-012 adds no dependency.
