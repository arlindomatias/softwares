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

### Search Returns No Results

**Symptom**: Search yields 0 results even for known queries.

**Possible causes and fixes**:

1. **Database name** — Verify the correct database is selected (pubmed, nucleotide, protein, etc.).

2. **Query syntax** — Use Entrez query syntax. See NCBI documentation for valid operators.

3. **Rate limiting** — If using many requests quickly, add a delay between requests.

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

1. **Large result sets** — Limit `retmax` in search queries to avoid huge ID lists.

2. **Network latency** — If NCBI servers are slow, consider adding delays between stages.

3. **Resource caps** — Check configured output limits in Settings.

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