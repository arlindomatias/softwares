# entrez-gui — Troubleshooting Guide

## Common Issues

### App Won't Start

**Symptom**: Application fails to launch or crashes immediately.

**Possible causes and fixes**:

1. **Missing dependencies** — Run `npm install` to install all dependencies.

2. **Electron not found** — If `electronDist` is misconfigured, set it:
   ```bash
   electronDist=~/.cache/electron npm run build
   ```

3. **Configuration error** — Check `electron-builder.yml` for correct platform targets.

### Binary Not Found

**Symptom**: "BINARY_NOT_FOUND" error when running commands.

**Possible causes and fixes**:

1. **EDirect not installed** — NCBI Entrez Direct must be installed separately.
   - Linux: `wget https://eutils.ncbi.nlm.nih.gov/entrez/utils/download/edirect.tar.gz && tar xzf edirect.tar.gz && export PATH="$PATH:$PWD/edirect"`
   - macOS: `brew install edirect`
   - Windows: Download from NCBI and add to PATH

2. **Binary directory misconfigured** — Set the correct path in Settings → Binary Directory.

3. **PATH not include EDirect** — Ensure `esearch`, `efetch`, etc. are in your PATH.

4. **Only Search fails** — Search needs `nquire`, which ships with Entrez Direct. Check Settings → Diagnostics: if `nquire` is missing, reinstall Entrez Direct or point the binary directory to a copy that has it. The other views do not use it.

### Search Returns No Results

**Symptom**: Search yields 0 results even for known queries.

**Possible causes and fixes**:

1. **Database name** — Verify the correct database is selected (pubmed, nucleotide, protein, etc.).

2. **Query syntax** — Use Entrez query syntax. See NCBI documentation for valid operators.

3. **Rate limiting** — If using many requests quickly, add a delay between requests.

4. **Accents or other characters** — Accents are removed before the term is sent (`café` is searched as `cafe`). A term that still has non-ASCII characters is rejected with a validation message.

5. **Warnings from NCBI** — The result lists NCBI's own messages (for example "No items found." or a phrase it did not find). They usually name the cause.

### Search Shows IDs Without Titles

**Symptom**: The table has only the UID column and a warning that titles, authors, and years are unavailable.

**Cause**: Search reads the titles with a second request (`esummary`) for the current page. That request failed, timed out of its own accord, or returned data that did not match the page. The IDs are still valid; try again or use **Summarize selected**. Pages of more than 100 results (only possible in old saved searches) never load titles.

### PubMed Stops at 9,999 Records

**Symptom**: **Next** is disabled before the end of a large PubMed result.

**Cause**: PubMed serves only the first 9,999 records of a search. Narrow the query or add a date range.

With **Use NCBI history server** selected, a search above this limit also downloads every matching ID and can reach the timeout. Raise the timeout in Settings or clear that option.

### Fetch Shows a Warning and No Records

**Symptom**: Fetch shows "NCBI returned no records for this request. Check the IDs and the database." and an empty state.

**Causes and fixes**:

1. **Unknown ID or wrong database** — NCBI answered without error but with no record (for an unknown PubMed ID, the `abstract` format returns only `1.` and the `xml` format only an XML declaration). Check the IDs and the database.
2. **Some IDs missing** — When only some IDs of a PubMed `xml` request come back, the result lists the records found and a warning names up to 10 missing IDs.
3. **Real failures** — Formats such as `medline` end with an error (`EMPTY RESULT`, `QUERY FAILURE`) for an unknown ID; that is shown as an error, not as this warning.

### Export Format Issues

**Symptom**: Exported format doesn't match expected output.

**Possible causes and fixes**:

1. **Format selection** — Ensure the correct `-format` value is chosen (pubmed, xml, gb, fasta, etc.).

2. **Field mappings** — Some formats have different field structures; check the export documentation.

### Keychain Secrets Not Persisting

**Symptom**: API key or email not saved between sessions.

**Possible causes and fixes**:

1. **safeStorage unavailable** — On Linux, safeStorage may use a plaintext fallback. Check the diagnostics output (`diagnostics:run`) for the storage backend being used.

2. **Permissions** — Ensure the app has necessary permissions for keychain access on macOS.

3. **Manual reset** — Use Settings → Reset to restore defaults if configuration is corrupted.

### Playwright Tests Failing

**Symptom**: E2E or playback tests fail.

**Possible causes and fixes**:

1. **Test environment** — Ensure `ENTREZ_LIVE_TEST` is unset for offline test mode.

2. **Binary fixtures** — Verify offline binaries exist under `tests/fixtures/qa/offline-binaries/`.

3. **Selector changes** — If UI changes, update Playwright selectors in `tests/e2e/flows.spec.ts`.

4. **Resource limits** — Increase timeouts if pipelines are slow.

### TypeScript/Lint Errors

**Symptom**: `npm run typecheck` or `npm run lint` reports errors.

**Possible causes and fixes**:

1. **Import violations** — Renderer files must not import `node:`, `electron:`, or `src/core/**`.

2. **Zod schema mismatches** — IPC payloads must match defined schemas in `src/shared/ipc/`.

3. **Preventable warnings** — The `MODULE_TYPELESS` warning is pre-existing and not actionable.

### CSP Violations

**Symptom**: "Refused to load the script" or other CSP errors.

**Possible causes and fixes**:

1. **Development mode** — Development builds use a different CSP than production.

2. **Inline scripts** — Remove any inline `<script>` tags from HTML.

3. **Remote origins** — Ensure all resources are local; no external URLs in production build.

### macOS Gatekeeper Issues

**Symptom**: App is blocked by Gatekeeper on macOS.

**Possible causes and fixes**:

1. **Hardened runtime** — The app uses `hardenedRuntime: true` in packaging config. This may block some operations.

2. **Entitlements** — Check `resources/entitlements.mac.plist` for required entitlements.

3. **Notarization** — For distribution, enable notarization with `NOTARIZE=1` and Apple credentials.

### Windows Signing Issues

**Symptom**: Installer fails signature verification or SmartScreen warning.

**Possible causes and fixes**:

1. **Code signing** — Electron-builder requires `CSC_LINK` or `WIN_CSC_LINK` for signing.

2. **Force code sign** — Set `forceCodeSigning: false` to allow unsigned builds for testing.

3. **Portable mode** — Use the portable ZIP instead of NSIS installer for unsigned distribution.

## Performance

### Slow Pipeline Execution

**Symptom**: Commands take too long or timeout.

**Possible causes and fixes**:

1. **Large result sets** — In Free Command, a broad `esearch` downloads its whole ID list before the next stage starts; narrow it with a date range and limit the records with `-start` and `-stop` (the presets do this and finish in 3 to 5 s). Choose a smaller **Results per page** in Search. The timeout in Settings covers the whole search (the ESearch request, the summaries, and any history step together), not each step.

2. **Network latency** — If NCBI servers are slow, consider adding delays between stages.

3. **Resource caps** — Check configured output limits in Settings.

4. **Cancel and timeouts** — Cancel, the timeout, and the output limit end every process a stage started (on Linux and macOS the whole process group, on Windows the whole tree with `taskkill`): SIGTERM first, then a forced kill after 2 seconds. A process that left its group on its own (for example with `setsid`) cannot be reached; the run still ends about half a second after the forced kill, but that process keeps running until it finishes.

### High Memory Usage

**Symptom**: App consumes excessive memory during fetch/export.

**Possible causes and fixes**:

1. **Streaming** — Large exports are streamed; avoid loading entire results into memory.

2. **Truncation** — Enable output limits to cap memory usage.

3. **Garbage collection** — Ensure proper cleanup between pipeline stages.

## Getting Help

- **GitHub Issues** — Report bugs and feature requests at the project repository.
- **NCBI EDirect Documentation** — Consult the official EDirect guide for command details.
- **Discussions** — Check the project Discussions page for Q&A.