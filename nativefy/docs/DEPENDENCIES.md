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

Alternatives considered:

- Default features, or adding `wgpu`. This adds a GPU renderer with CPU fallback. A trial release build was 22,398,800 bytes. NAT-003 should compare renderers before this is final.
- Other GUI toolkits were not evaluated. Iced is the planned stack.

Binary size: 14,556,720 bytes for the default release profile. It is 10,088,880 bytes after `strip`. The `wgpu` trial used the same profile, unstripped. No speed or memory benchmark was run.

Native requirements, observed on Ubuntu 26.04.1:

- The binary links only `libc`, `libm` and `libgcc_s`.
- On Wayland it loaded `libwayland-client0`, `libxkbcommon0`, `libx11-6`, `libx11-xcb1` and their dependencies at run time.
- The build uses `dlopen` for Wayland, so no `-dev` package should be needed. This machine has them installed. A clean system was not tried.
- X11 was not run. It may need further libraries.
- Text uses system fonts. None are bundled.
- Theme detection needs the XDG desktop portal on the session bus.

The Linux dependency tree has no HTTP or TLS client crate. License expressions of locked Linux crates are permissive or offer a permissive choice. Notices, attribution and advisories are not yet reviewed.

## Harper

Audited on 2026-12-28 for NAT-002. `harper-core =3.2.0` with default features off. Apache-2.0.

Cleared for development with conditions. **Not cleared for binary distribution as published.** `harper-brill` embeds models trained on CC BY-NC-SA treebanks. The dictionary appears to derive from SCOWL and needs its notices.

See the [full audit](HARPER_AUDIT.md) for inventory, coverage, costs and alternatives.

## Procurement checklist

1. Record purpose, alternatives, maintenance, native runtime requirements, feature flags, size and benchmark impact. Prefer Rust. Accept justified C/C++ dependencies. Avoid requiring Java, Node or Python on end-user systems.
2. Inventory direct, transitive, bundled and downloaded assets separately. Review SPDX expressions, exceptions, source attribution, rights to modify, generate derived indexes and redistribute. Keep notices with each release and pack. Check lockfile advisories and provenance.
3. If terms conflict or remain unclear, exclude that artifact. Evaluate another existing permissive engine behind the same contract if Harper fails. Do not silently drop US or UK coverage.
4. Evaluate Rust candidates for ZIP/XML streaming, Markdown parsing with offsets, SQLite, D-Bus portals and credential stores through small tests. Avoid committing to a crate until it passes its fixtures.
5. Candidate vocabulary sources include [MeSH](https://www.nlm.nih.gov/mesh/) and [Gene Ontology](https://geneontology.org/). Review each dataset and release separately. PubMed describes subject coverage. Indexing there conveys no license to redistribute articles or train models.

Reference specifications for implementation include [XDG directories](https://specifications.freedesktop.org/basedir/latest/), [Secret Service](https://specifications.freedesktop.org/secret-service/latest/), [Windows credentials](https://learn.microsoft.com/en-us/windows/win32/api/wincred/) and [Windows shortcut registration](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-registerhotkey).
