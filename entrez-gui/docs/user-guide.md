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

- **Entrez Direct binary path** — Location of `esearch`, `efetch`, `esummary`, `elink`, `epost`, `einfo`, `xtract`, and `nquire` (Search uses `nquire`)
- **API key** (optional) — For higher rate limits on NCBI requests
- **Email** — Required by NCBI for some operations

## Core Features

### Search

1. Choose a database (default: `pubmed`). Click the field or its arrow (or press the Down arrow key) to open the list of all NCBI databases, each with its name and description; the current one is marked. Pick one with the mouse, or with the arrow keys and Enter; Escape closes the list. Once you start typing, the list shows only the matches (by name or description). You can also type any other database name; if nothing matches, the name is used as typed. The same field is used in Summary, Fetch, and Links (source and target).
2. Enter your query in the search box
3. Optionally choose **Sort** (Default, relevance, pub date, Author, or Journal), a date filter, and **Results per page** (10, 20, 50, or 100; the default is 20)
4. Click **Run search**
5. The result shows the number of matches and a table with the UID and, when NCBI provides them, the title, authors, and year. Only the columns that have data appear. The line "Showing 1-20 of N" tells you where you are.
6. Use **Previous** and **Next** to move through the pages. A page change repeats the search you last ran at a new offset; edits you made in the form afterwards apply to the next **Run search**. A new search starts at page 1.
7. Select rows to continue with **Summarize**, **Fetch**, or **Link**

Notes:

- Results come back in the order NCBI gives them, so **Sort** works. NCBI ignores the sorts "Title" and "Volume" for PubMed; saved searches that use them still run and NCBI's own message is shown.
- PubMed returns only the first 9,999 records of a search. When a search matches more, the view says so and **Next** stops at that limit. Narrow the query or use a date filter to reach older records.
- If the titles, authors, and years cannot be loaded, the search still shows the IDs with a warning.
- Accents in the term are removed before the search is sent (for example `café` becomes `cafe`); a term with other non-ASCII characters is rejected with a message.
- Search sends its request to NCBI directly through `nquire` and does not use your API key, so it runs at the rate without a key.
- With **Use NCBI history server**, only the first page creates a history session; **Previous** and **Next** do not create new ones. When you replay a saved search from History, its term, offset, and page size are restored.

### Summary

- Enter one or more UIDs (comma-separated or from search results)
- Click **Summary** to retrieve record information
- View UID-keyed rows with fields like title, authors, PMID
- The `uid` column is shown once; the `Id` column is hidden when it equals the UID in every row
- Authors are shown as readable text (for example `Yao J, Eyamie J, Henderson SB`); exports and the raw output keep the original data

### Fetch

- Select UIDs and a format (PubMed XML, GenBank, FASTA, etc.)
- Click **Fetch** to retrieve the data
- Results can be exported in multiple formats
- The result line counts the records for FASTA and GenBank (for example `2 records`) and shows `N of M records` for table formats; for plain text formats (abstract, medline, apa, text) it shows no count, because the app cannot know it
- If NCBI returns no record (for example an unknown ID), the view shows a warning and an empty state instead of a result. When some IDs of a PubMed XML request are missing from the answer, a warning names up to 10 of them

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
- Each distinct warning is shown once per result; editing the text or choosing a preset clears an earlier preview and its error
- The presets finish in about 3 to 5 s. A broad search downloads its whole ID list before the next stage starts and can reach the timeout, so narrow it (for example with `-datetype pdat -mindate 2024/01 -maxdate 2024/01`) and limit the records with `-start` and `-stop`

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