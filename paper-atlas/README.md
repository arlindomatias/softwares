# Paper Atlas

A local article library in the style of the legacy Mendeley Desktop.
Metadata and PDFs live in one SQLite file that you can move or sync.
The interface is in English by default. The toolbar switches it to Brazilian Portuguese.

## Run

Needs Node 24 or newer on Linux.

```bash
npm install
npm start
```

Open <http://127.0.0.1:4317>. The server accepts only local connections.

To try the example library, work on a copy:

```bash
cp data/example.sqlite /tmp/example.sqlite
PAPER_ATLAS_DB=/tmp/example.sqlite npm start
```

## Portable version

`npm run package` builds `release/paper-atlas`, one file of about 125 MB.
It runs on 64-bit Intel or AMD Linux with glibc 2.28 or newer. Node is not needed there.

- Open the file. It starts the server and shows the library in the browser.
- Open it again to return to a running library.
- **Quit** stops the program. Closing the tab does not.
- A `library.sqlite` in the same folder is used first, so both can travel together.
- After a copy, the file may need permission to run: `chmod +x paper-atlas`.

## Ubuntu package

Build it after `npm install`, then install it:

```bash
scripts/build-deb.sh
sudo apt install ./release/deb/paper-atlas_0.2.0_amd64.deb
```

- Paper Atlas appears in the application menu and opens in the browser.
- `sudo apt remove paper-atlas` removes the program and keeps the library.

## Windows installer

GitHub builds `paper-atlas-windows-setup.exe` on every push that changes this folder.

- It needs no administrator and adds Paper Atlas to the Start menu.
- It closes a running Paper Atlas before it replaces or removes it.
- Removing the program keeps the library.
- Windows can warn about an unknown publisher, because the program is not signed.

## Library file

- The first run creates `~/.local/share/paper-atlas/library.sqlite`.
- The library dialog opens, creates or moves a library.
- The chosen path is saved in `~/.config/paper-atlas/config.json`.
- `PAPER_ATLAS_DB` overrides that path.
- In a cloud folder, use the library on one computer at a time.
- Any change can make the cloud client upload the whole file again.
- Git ignores every library except `data/example.sqlite`.

## PDFs

- The app looks for a DOI in the first three pages.
- PDFs without a DOI are added and marked for review.
- The system viewer opens a copy in `~/.cache/paper-atlas`.
- Notes saved in that copy do not return to the library.

## Development

| Command | Action |
|---|---|
| `npm run dev` | Server and Vite with reload, on port 5173 |
| `npm test` | All tests |
| `npm run package` | Portable executable |
| `npm run typecheck` | Type check |

| Path | Contents |
|---|---|
| `src/lib/` | Pure functions: DOI, Crossref, citations, BibTeX, RIS |
| `src/server/` | API, database, PDF text |
| `src/client/` | React interface |
| `docs/` | Plan, API and agent tasks |

## Data sources

Metadata comes from the public [Crossref](https://www.crossref.org) API. Only the DOI is sent.
The example PDF is Piwowar et al. 2007, <https://doi.org/10.1371/journal.pone.0000308>, under a Creative Commons Attribution license.
