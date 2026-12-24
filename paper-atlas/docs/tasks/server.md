# Task: server

Implement everything in `docs/api.md`.

- `app.ts` exports a factory that takes its dependencies (database path, fetch, config and cache folders, opener), so tests can replace them.
  `main.ts` starts it on 127.0.0.1:4317 and serves `dist/` when it exists.
- The lib agent is writing `src/lib` now. Code against the signatures. If a stub is not ready, wait for it or mock it in tests.
- Database: `foreign_keys=ON`, `journal_mode=DELETE`, `user_version=1`, parameters only, transactions for multi-step writes.
- Default library: `~/.local/share/paper-atlas/library.sqlite`, created on first use.
- `move`: copy with SQLite (`VACUUM INTO`), open and check the copy, save the config, then delete the old file. Never overwrite an existing file.
  `open` accepts only a Paper Atlas database. `create` never overwrites. A failure keeps the current library open.
- If the configured library is missing, such as an unmounted cloud folder, do not create an empty one there. The API reports it and `/library` and `/fs` still work.
- Security: reject requests whose `Host` or `Origin` hostname is not `localhost` or `127.0.0.1`. Pass `xdg-open` its path as an argument, with no shell.
- Crossref: encode the DOI in the URL, 15 s timeout, generic User-Agent `paper-atlas/0.1`.
- PDF text: `pdfjs-dist` legacy build. A broken or encrypted PDF must not crash the server.
- Import: duplicates by DOI, against the library and within the file.
- Tests in `tests/server/` call the app without a port, on temporary databases. Build small PDFs in the test.
