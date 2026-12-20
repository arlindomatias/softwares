# entrez-gui

Cross-platform Electron + TypeScript desktop GUI for NCBI Entrez Direct command-line tools.

## Overview

entrez-gui provides a graphical interface for NCBI Entrez Direct (EDirect) tools, enabling:

- **Search** (`nquire` ESearch request plus `esummary`) — Query NCBI databases; results show UID, title, authors, and year with paging, in NCBI's order
- **Summary** (`esummary`) — Get summary information for UIDs
- **Fetch** (`efetch`) — Retrieve sequences, articles, and other data in various formats
- **Links** (`elink`/`einfo`) — Explore cross-database relationships
- **History** (`epost`/`WebEnv`) — Save and manage query histories
- **Free Command** — Allowlisted pipeline mode with argument arrays only

## Features

- **Cross-platform** — Linux, macOS, Windows
- **Secure** — `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, production CSP
- **Offline-first** — All tests run without network access; fixtures and mocks used throughout
- **Free Command mode** — Safe pipeline execution with metacharacter rejection and allowlisted executables
- **Export** — Output results in `txt`, `xml`, `csv`, `tsv`, `json` formats
- **Settings** — Persistent configuration with keychain-backed secret storage

## Installation

```bash
# Clone the repository
git clone <repository-url>
cd entrez-gui

# Install dependencies
npm install

# Development mode
npm run dev

# Build
npm run build

# Package
npm run package
```

## Documentation

- [User Guide](docs/user-guide.md) — Getting started, feature guides
- [Development Guide](docs/development.md) — Setup, building, testing
- [Troubleshooting Guide](docs/troubleshooting.md) — Common issues and solutions

## Project Structure

```
entrez-gui/
├── docs/              # Documentation (Markdown files)
├── src/               # Source code (TypeScript)
│   ├── core/          # Backend: command runners, parsers, handlers
│   ├── main/          # Electron main process
│   ├── preload/       # Preload bridge API
│   └── renderer/      # React frontend
├── tests/             # Test suites (vitest, playwright)
├── scripts/           # Build and CI scripts
├── electron-builder.yml  # Packaging configuration
└── package.json       # Project metadata and scripts
```

## License

MIT. See the `LICENSE` file for details.