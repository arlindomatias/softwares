# Stage 3 Gate Validation

- Date: 2026-12-17
- Gate: G3 — QA
- Owner: `qa-engineer`
- Validator: `orchestrator`

## Files inspected
- `docs/acceptance.md` (G3 definition of done and criterion IDs)
- `docs/qa-report.md` (traceability matrix, command results, defect log, residual gaps)
- `playwright.config.ts`, `tests/integration/vitest.config.ts`
- `tests/integration/helpers.ts`, `handlers.test.ts`, `free-command.test.ts`, `settings-and-secrets.test.ts`, `export-and-ipc.test.ts`
- `tests/e2e/helpers.ts`, `smoke.spec.ts`, `security.spec.ts`, `execution.spec.ts`, `settings.spec.ts`, `flows.spec.ts`
- `tests/fixtures/qa/offline-binaries/{linux,mac,windows}/**`, `tests/fixtures/qa/scenarios/*.json`, `tests/fixtures/qa/export.expected.{txt,xml,csv,tsv,json}`, `tests/fixtures/qa/fake-userdata/**`
- `src/renderer/styles.css` (modal dialog overflow fix)

## Defects found, routed, and revalidated
1. **QA fake XML fixtures** (`tests/fixtures/qa/offline-binaries/{linux,mac}/{elink,elinks,esummary}`): missing outer closing tags (`</eLinkResult>`, `</eSummaryResult>`), causing `INTERNAL_ERROR: Unclosed tag` in the pipeline parser. Fixed by `qa-engineer`; fake output is now well-formed and newline-terminated.
2. **Playwright strict-mode violation** (`tests/e2e/flows.spec.ts`, search query-translation assertion resolved to two elements): fixed by `qa-engineer` with a scoped/first locator.
3. **Custom fake `epost` script** stripped the trailing newline from stdin via command substitution; fixed by `qa-engineer` to capture stdin bytes directly (`cat > file`) so `12345\n67890\n` is asserted exactly.
4. **Modal dialog overflow** (HISTORY-03, default 800x600 Electron window): with the import-history validation error shown, the primary action button fell outside the viewport and was unreachable. Routed to `ui-engineer`, fixed in `src/renderer/styles.css` (`.dialog-overlay { overflow-y: auto; }`; `.dialog { margin: auto; max-height: calc(100vh - 40px); overflow-y: auto; }`), rebuilt, and revalidated by E2E.

All defects are resolved; no product defect remains open at G3.

## Independent orchestrator validation
- `npm run typecheck` -> exit 0
- `npm run lint` -> exit 0 (only pre-existing Node `MODULE_TYPELESS_PACKAGE_JSON` warning for `eslint.config.js`)
- `npm test` -> exit 0: 36 test files / 276 tests passed (core + renderer unit/component)
- `npx vitest run --config tests/integration/vitest.config.ts` -> exit 0: 4 test files / 36 tests passed (IPC handlers, Free Command, settings/secrets, export/IPC with fake runner and temporary userData)
- `npm run build` -> exit 0 (`out/main/index.js`, `out/preload/index.js`, `out/renderer/index.html` + assets)
- `npx playwright test` -> exit 0: 17/17 tests passed (smoke, security SEC-01/02/03/04/08/11/12, execution EXEC-09/10/13/14, settings EXEC-15/PLAT-04/SETTINGS-01, and flows SEARCH/SUMMARY/FETCH/HISTORY/EXPORT/FREE/LINKS)
- `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` -> all OK (no unapproved frozen-doc changes)
- Traceability check: all 78 criterion IDs from `docs/acceptance.md` section 4 appear in `docs/qa-report.md` with PASS/FAIL/SKIP and evidence.

## Scope notes
- Automated E2E executes the built Electron app on Linux with isolated temporary profiles and fake binaries configured via `settings.binaryDirectory`; no network or live NCBI calls. Chromium `--no-sandbox` is a test-harness launch flag only.
- `TEST-01` PASS: all automated suites are offline with `ENTREZ_LIVE_TEST` unset.
- `TEST-02` PASS: traceability matrix covers every criterion ID.
- `TEST-03` SKIP at G3: final STATUS evidence is completed at G6.
- `PLAT-01..03` SKIP at G3: packaging is a Stage 4 G4 deliverable.
- `LIVE-01..05` SKIP: opt-in manual live smoke not run (`ENTREZ_LIVE_TEST` unset; no real Entrez Direct installation used).
- macOS/Windows runtime E2E is not available in this Linux harness; those platforms are covered by unit/integration tests and fixture inspection.

## Results
- G3 deliverables: PASS — `playwright.config.ts`, integration suite, E2E suite, fake binaries/scenarios/golden exports, and `docs/qa-report.md` complete.
- G3 E2E-required criteria: PASS — SEC-08, SEC-11, SEC-12, EXEC-09, EXEC-10, EXEC-13, EXEC-14, EXEC-15, FREE-07/08/09, HISTORY-02/03, EXPORT-01, PLAT-04, SETTINGS-01, plus SEARCH/SUMMARY/FETCH/LINKS flows.
- Regression check: PASS — unit (276), integration (36), and E2E (17) all green; frozen docs unchanged.

## Gate decision
PASS

## Next action
Advance to Stage 4 — Docs + Packaging (`docs-engineer` and `core-engineer`): `README.md`, `docs/user-guide.md`, `docs/development.md`, `docs/troubleshooting.md`, English-only documentation matching behavior, and electron-builder Linux/macOS/Windows packaging configuration with recorded build/config evidence (PLAT-01..03).
