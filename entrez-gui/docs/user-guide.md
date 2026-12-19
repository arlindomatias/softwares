# entrez-gui — User Guide

## Getting Started

### Launching the App

After installing, launch `entrez-gui` from your applications menu or by running:

```bash
npm run dev
```

The app will open in a window with the Entrez search interface.

### First Run

On first launch, the app will use default settings. You can configure:

- **Entrez Direct binary path** — Location of `esearch`, `efetch`, `esummary`, `elink`, `epost`, `einfo`, `xtract`
- **API key** (optional) — For higher rate limits on NCBI requests
- **Email** — Required by NCBI for some operations

## Core Features

### Search

1. Select a database from the dropdown (default: `pubmed`)
2. Enter your query in the search box
3. Click **Search** or press Enter
4. Results show count, IDs, and allow navigation to summary/fetch

### Summary

- Enter one or more UIDs (comma-separated or from search results)
- Click **Summary** to retrieve record information
- View UID-keyed rows with fields like title, authors, PMID

### Fetch

- Select UIDs and a format (PubMed XML, GenBank, FASTA, etc.)
- Click **Fetch** to retrieve the data
- Results can be exported in multiple formats

### Links

- Use **elink** to find relationships between databases
- Use **einfo** (mode `available`) to explore available link targets for a database
- Modes: `available`, `target`, `neighbors`

### History

- **Save** — Use **Post** to save ID lists to NCBI WebEnv/query_key
- **List** — View saved history entries
- **Recall** — Reuse WebEnv/query_key from saved entries
- **Delete** — Remove history entries

### Free Command

- Construct pipelines with allowlisted executables only
- Use `|` to join stages
- Options like `-input`, `-output`, `-save` are rejected
- Use **Dry-run** to preview without executing

## Export

Results can be exported in these formats:

- `txt` — Plain text
- `xml` — XML format
- `csv` — Comma-separated values
- `tsv` — Tab-separated values
- `json` — JSON format

Click the **Export** button after a search/fetch to choose format and save.

## Settings

Configure application settings via the **Settings** panel:

- **Binary Directory** — Path to EDirect tools
- **API Key** — Optional NCBI API key (stored securely)
- **Email** — Your email for NCBI compliance
- **History** — Manage saved search histories
- **Secrets** — Keychain-backed storage for sensitive values

## Keyboard Shortcuts

- `Ctrl+/` / `Cmd+/` — Toggle help
- `Esc` — Close modals and dialogs

## Packaging

The app can be packaged for distribution:

- **Linux** — `npm run package` produces AppImage and Debian packages
- **macOS** — Produces DMG and ZIP archives
- **Windows** — Produces NSIS installers and portable ZIPs

See `electron-builder.yml` for packaging configuration details.