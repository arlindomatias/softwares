# entrez-gui

[![CI](https://github.com/arlindomatias/entrez-gui/actions/workflows/ci.yml/badge.svg)](https://github.com/arlindomatias/entrez-gui/actions/workflows/ci.yml)

A desktop app to search and download NCBI data (PubMed, Gene, Protein, SRA, GEO DataSets, and the other Entrez databases) without writing commands. It runs the official [Entrez Direct](https://www.ncbi.nlm.nih.gov/books/NBK179288/) tools on your computer and shows their results in tables you can page, select, and export.

![Search view with PubMed results](docs/images/search.png)

## What it does

| View | Use it to | Entrez Direct tools |
|---|---|---|
| **Search** | Query any NCBI database, with sort, date filter, and paging | `nquire`, `esummary` |
| **Summary** | See the summary fields of a list of IDs | `esummary` |
| **Fetch** | Download records as XML, abstract, MEDLINE, FASTA, GenBank, and other formats | `efetch` |
| **Links** | Find related records, citations, and records in other databases | `elink`, `einfo` |
| **History** | Reuse earlier searches and NCBI history sessions | `epost` |
| **Free Command** | Run your own Entrez Direct pipeline, with a preview and ready-made examples | the seven tools it allows |

Rows selected in one view can be sent to the next one, and results can be exported as `txt`, `xml`, `csv`, `tsv`, or `json`.

## Requirements

- **Linux.** This is the only system where the app has been tested. The code also covers macOS and Windows, but nobody has checked it there.
- **Node.js 22.12 or later** (24 is recommended; see `.nvmrc`) and Git.
- **Entrez Direct 27.** To install it in `~/edirect`:

  ```bash
  sh -c "$(curl -fsSL https://ftp.ncbi.nlm.nih.gov/entrez/entrezdirect/install-edirect.sh)"
  ```

## Install and run

There is no installer: the app runs from the source code.

```bash
git clone https://github.com/arlindomatias/entrez-gui.git
cd entrez-gui
npm ci
npm start
```

`npm start` builds the app and opens it. To update, run `git pull` and `npm ci`.

The app looks for Entrez Direct in the folder chosen in **Settings**, then in `EDIRECT_HOME`, then in `PATH`. If it is not found, set **Settings > Binary directory** to your `edirect` folder; **Settings > Diagnostics** shows what was found.

An NCBI API key and a contact email are optional, and are also set in **Settings**.

## Examples

- **Recent reviews on a topic:** in Search, use `asthma [MAJR] AND review [PT]`, sort by `pub date`, select the rows, and choose **Fetch** with the format `abstract`.
- **Protein sequences:** in Search, choose `protein`, use `insulin [PROT] AND human [ORGN]`, then **Fetch** with the format `fasta`.
- **Proteins of a gene:** in Links, use the source `gene`, the relationship **Target database** with `protein`, and the ID `672` (BRCA1).
- **Titles only, in Free Command:**

  ```
  esearch -db pubmed -query asthma -datetype pdat -mindate 2024/01 -maxdate 2024/01 | efetch -format uid -start 1 -stop 10 | esummary -db pubmed | xtract -pattern DocumentSummary -element Title
  ```

## Known limits

- PubMed gives access to the first 9,999 records of a search. Use a date filter to reach the others.
- In Free Command, a broad search downloads its whole ID list first and can reach the 30-second timeout (adjustable in Settings).
- Search results for some databases, such as `sra`, `gds`, and `taxonomy`, show only the IDs. Open them in Summary to see the details.

## Security and privacy

- The app contacts NCBI only, through Entrez Direct. It has no telemetry.
- Commands are started with argument lists, never through a shell, and Free Command accepts only seven Entrez Direct tools.
- The API key and email are encrypted with the system keychain. If there is none, they are kept in memory until the app closes. They are removed from results and error messages.
- The interface runs in Electron's sandbox, with no access to files or to Node.js, under a strict content security policy.

## Development

```bash
npm run dev               # app with hot reload
npm run typecheck
npm run lint
npm test                  # unit tests
npm run test:integration
npm run build && npm run test:e2e
```

The tests use fake Entrez Direct tools and never contact NCBI. CI runs all of them on Linux for every pull request.

```
entrez-gui/
├── src/
│   ├── core/       # commands, process runner, parsers, export (no Electron)
│   ├── main/       # Electron main process and its handlers
│   ├── preload/    # the only bridge between the interface and the main process
│   ├── renderer/   # React interface
│   └── shared/     # types and validation schemas
├── tests/          # unit, integration, e2e, and fixtures
└── docs/           # guides, specification, and decisions
```

## Documentation

- [User guide](docs/user-guide.md) and [troubleshooting](docs/troubleshooting.md)
- [Development guide](docs/development.md)
- Specification: [architecture](docs/architecture.md), [contracts](docs/contracts.md), [acceptance criteria](docs/acceptance.md), and [decision records](docs/adr/README.md)
- [Project status](docs/STATUS.md) and [test report](docs/qa-report.md)

## License

[MIT](LICENSE). Entrez Direct is a separate NCBI product and is not included.
