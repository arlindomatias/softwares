# Pinned versions

Recorded on 2026-12-23.

| Component | Version | Pinned in |
|---|---|---|
| Rust | 1.100.1 | `rust-toolchain.toml` |
| PDFium | chromium/8179, Linux and Windows x64, without V8 | `scripts/fetch-pdfium.sh` |
| `pdfium-render` | 0.9.8, feature `pdfium_8179` | `Cargo.toml` |
| `eframe` | 0.38.1 | `Cargo.toml` |
| `rusqlite` | 0.44.0 | `Cargo.lock` |
| `interprocess` | 2.4.11 | `Cargo.lock` |
| `reqwest` | 0.13.5 | `Cargo.lock` |
| `keyring` | 4.2.0 | `Cargo.lock` |
| `serde_json` | 1.0.157 | `Cargo.lock` |
| `tokio` | 1.55.0 | `Cargo.lock` |
| `jiff` | 1.1.1 | `Cargo.lock` |
| Inter | 4.1, `Inter-Regular.ttf` | `crates/reader-desktop/fonts/` |
| Lucide | `lucide-static` 1.96.0, 18 icons | `packaging/icons.py` |

PDFium archive SHA-256 for Linux: `b4766a6bf2856efbcc6c3cc7d6ae9022bdc6bb36ddc1acdd92d1f1873f773f4b`

PDFium archive SHA-256 for Windows: `836a77c9053f624839c66010cddea7b675628a36b8831d2330178bb169d241b6`

Build 8179 is the newest one that `pdfium-render` 0.9.8 supports. Upgrade both together.

## Test PDFs

Kept outside git in `~/.local/share/landscape-pdf-reader-corpus/`.

| File | Case | Pages | Source | SHA-256 |
|---|---|---|---|---|
| `paper-two-column.pdf` | Multi-column paper | 12 | https://arxiv.org/pdf/1512.03385v1 | `1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a` |
| `long-book.pdf` | Long book | 471 | https://arxiv.org/pdf/2106.10165v2 | `39431828579ea31513eb6de8d6a4bee3d524d8a4f398537d5a0b3900dba92361` |
| `graphics-manual.pdf` | Graphics-heavy manual | 1324 | https://github.com/pgf-tikz/pgf/releases/download/3.1.12/pgfmanual-3.1.12.pdf | `32cef61a3161754763a6368ea9ed67d07127dd37b7576db7c2cbefa56faf087c` |
| `scan-large.pdf` | Large scan | 568 | https://archive.org/download/originofspecies00darwuoft/originofspecies00darwuoft.pdf | `6f04f39b2a590a7864c4e9d24fa17da24dea26f4e0a8b8cbc70fc11484c2aa3c` |

## Worker transport

The desktop starts the PDF worker as a child process. They exchange length-prefixed `postcard` messages over stdin and stdout. The types are in `crates/reader-core/src/protocol.rs`.
