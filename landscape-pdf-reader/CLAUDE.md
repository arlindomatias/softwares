# Landscape PDF Reader

Structure: none (desktop application)

A fast, offline PDF reader with two windows. One window shows the page. The other is the Control Panel.

The full specification is `landscape-pdf-reader-plan.md`. Read only the section needed for the task. The plan wins if this file disagrees.

## Status

- Milestones 1, 2, 3, 4 and 6 passed their exit tests.
- Results and known limits: `milestone-1.md`, `milestone-2.md`, `milestone-3.md`, `milestone-4.md`, `milestone-6.md`.
- Scrolling is smooth on a real display when the GPU clock is high. KWin with NVIDIA power saving loses frames in every program.
- Session restore, worker recovery, opening files in the running reader, PDFs with a password and the `.deb` package work. The package was not tried on a full Ubuntu 24.04 desktop.
- Milestone 5, local models, is on hold. The user decided this on 2026-12-24.
- Chat uses Gemini by default. The user can change service and model.
- Translation uses DeepL, chosen by the user. Azure was dropped.
- Notes: `~/.local/share/landscape-pdf-reader/notes.sqlite`. Tests never open it.
- Files open by dialog, by drop on the panel, or by command line. `wayland_drop.rs` exists because winit 0.30 has no drops on Wayland.
- Task list: `agent-tasks.md`. Pinned versions: `versions.md`.
- Windows and Ubuntu packages are built by hand in `.github/workflows/landscape-pdf-reader-windows.yml`. The user installed 0.1.3 on Windows on 2026-12-30 and it worked.
- Update this section when a milestone passes its exit test.

## To implement later

- Add an entry to **Menu** that opens the folder of the current PDF in the system file manager. This is B25 in `agent-tasks.md`.

## Stack

- Language: Rust, in one Cargo workspace.
- Interface: `egui` through `eframe`.
- PDF engine: PDFium through `pdfium-render`.
- Baseline: Ubuntu 24.04 LTS, x86-64, Wayland and X11.

## Workspace

| Crate | Responsibility | Plan milestone |
|---|---|---|
| `reader-core` | IDs, commands, focus, history, worker messages | 1 |
| `reader-desktop` | Windows, input, textures, overlays, Control Panel | 1 |
| `reader-pdf` | PDFium worker: rendering, text, outlines, links | 1 |
| `reader-store` | SQLite notes, session, text index, credentials | 3 |
| `reader-services` | Translation, chat, model downloads | 3 |
| `reader-inference` | Offline model worker | 5 |

Create a crate only when its milestone needs it.

## Rules that must hold

**Source PDF**
- Open PDFs read-only. Never write to them.
- Annotations are overlays stored in SQLite.

**Network and privacy**
- Reading, search and annotation work offline.
- Selecting text never triggers a network request.
- Show what will be sent before any remote request.
- Keep API keys in the OS credential store only.
- Never log keys, excerpts or prompts.
- Treat PDF text as untrusted. It cannot trigger actions.
- Never download a model without explicit confirmation.

**Architecture**
- `reader-core` does not depend on egui, PDFium or OS paths.
- All PDFium handles stay inside the PDF worker.
- One thread per process owns every PDFium call.
- Never block the egui event loop.
- Network and inference run outside the interface process loop.
- Discard late render results from obsolete document revisions.
- Pin the PDFium build and `pdfium-render` together.

**Windows and state**
- The Control Panel is the root viewport.
- Viewers use `show_viewport_deferred` with a stable `ViewportId`.
- Capture the target viewer when an action starts.
- Clicking a viewer targets it. Hovering never does.
- A subtab is visible in at most one viewer.
- Subtabs share the document, index and annotations.
- Each subtab owns its position, zoom, selection and history.
- Closing the panel hides it while a viewer is open.

## Milestones

Work on one at a time. Finish its exit test first. Details are in section 7 of the plan.

1. Rendering prototype
2. Reading workspace
3. Study tools
4. Document chat
5. Local models
6. Release validation

### Milestone 1 scope

- Two native windows, panel and viewer.
- Read-only PDFium worker.
- Page navigation and zoom.
- Benchmark harness.
- Exit test: measure first page time alongside Evince.
- Exit test: hide and restore the panel while scrolling.
- Exit test: the PDF hash is unchanged.

## Commands

Run `scripts/fetch-pdfium.sh` once before building `reader-pdf`.
Build the whole workspace before running `reader-desktop`. It starts `reader-pdf-worker`.

```bash
cargo build --workspace
cargo run -p reader-desktop
cargo test --workspace
cargo clippy --workspace --all-targets
cargo fmt --all
```

`scripts/build-deb.sh` builds the Ubuntu package. Run it on Ubuntu 24.04.

Use `--release` for every performance measurement.

## Working rules

- Check crate versions and APIs in the docs before use.
- Test state transitions and coordinate conversion in `reader-core`.
- Performance numbers in the plan are targets, not results.
- Run every window test off screen with `bench/off_screen.py` or `--private-display`.
- Do not commit `target/`, model weights or personal PDFs.
