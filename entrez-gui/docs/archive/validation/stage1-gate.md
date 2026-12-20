# Stage 1 Gate Validation

- Date: 2026-12-16
- Gate: G1 — Foundation
- Owner: `core-engineer`
- Validator: `orchestrator`

## Files inspected
- `AGENTS.md`
- `docs/architecture.md` (sections 4.1–4.4, 5.1–5.2)
- `docs/contracts.md` (sections 2, 9, 10)
- `docs/acceptance.md` (G1 criteria, SEC-01..07, SEC-10, TEST-01)
- `docs/adr/005-custom-protocol-csp.md`
- `package.json`, `tsconfig.node.json`, `tsconfig.web.json`, `vitest.config.ts`, `electron.vite.config.ts`
- `src/main/window.ts`, `src/main/index.ts`, `src/main/ipc.ts`, `src/main/routes.ts`
- `src/main/services/settingsService.ts`, `src/main/services/secretsService.ts`
- `src/core/ipc/validate.ts`, `src/core/freeCommand/validate.ts`, `src/core/redaction.ts`
- `src/core/discovery/binaryDiscovery.ts`, `src/core/history/localHistoryStore.ts`
- `src/core/runner/types.ts`, `src/core/runner/fakeRunner.ts`, `src/core/runner/realRunner.ts`
- `src/preload/index.ts`, `src/shared/api.ts`, `src/renderer/index.html`, `src/renderer/main.tsx`
- `tests/unit/core/ipcValidation.test.ts`, `tests/unit/core/windowSecurity.test.ts`, `tests/unit/core/preloadSurface.test.ts`, `tests/unit/core/rendererSecurityStatic.test.ts`
- `tests/unit/core/settings.test.ts`, `tests/unit/core/secrets.test.ts`, `tests/unit/core/historyStore.test.ts`, `tests/unit/core/binaryDiscovery.test.ts`, `tests/unit/core/runner.test.ts`, `tests/unit/core/freeCommand.test.ts`, `tests/unit/core/shared/schemas.test.ts`
- `tests/fixtures/core/settings.v1.json`, `tests/fixtures/core/free-command.injection.txt`

## Checks performed
- Verified frozen docs were not modified after Stage 0 (`docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md`, `docs/PLAN.md` mtimes predate Stage 1).
- Inspected hardened `BrowserWindow` options: security flags under `webPreferences`, `show: false`, `ready-to-show`, packaged `devTools: false`, `setWindowOpenHandler` deny, and `will-navigate` origin allowlist with custom `app://` origin normalization.
- Inspected custom `app://entrez-gui` protocol registration and path traversal guard in `src/main/index.ts`; built `out/renderer/index.html` contains the exact production CSP with no inline scripts/styles, `unsafe-eval`, remote origins, or dev exceptions.
- Inspected preload bridge: exposes only `window.entrezGui` with exact contract namespaces/no generic invoke/send/on methods; no raw `ipcRenderer`, `process`, `require`, `fs`, `shell`, or `child_process` exposed.
- Inspected IPC pipeline: owned sender webContents check, main-frame equality check (`senderFrame === sender.mainFrame`), frame URL origin check, strict envelope validation, strict per-channel Zod payload validation, normalized error responses, and fail-closed NOT_FOUND for Stage 2 domain stubs.
- Inspected process runner: `shell: false`, argv arrays, piped stage stdio, timeout/cancel/output-cap handling, narrow Windows wrapper adapter; fake runner spawns nothing.
- Inspected secrets service: memory-only fallback and Electron `safeStorage` encrypted `secrets.bin` support; no secret values returned in status. Async `safeStorage` migration remains assigned to Stage 2 (SEC-09).
- Inspected renderer source imports: no `node:*`, `electron`, or `src/core` imports. Static test asserts this.
- Revalidated after a G1 remediation round that added subframe rejection, BrowserWindow/preload/CSP tests, and `app://` navigation origin normalization.

## Commands run
- `npm run typecheck` -> exit 0
- `npm run lint` -> exit 0 (only pre-existing Node module-type warning for `eslint.config.js`)
- `npm test` -> exit 0 (`Test Files 11 passed (11)`, `Tests 66 passed (66)`)
- `npm run build` -> exit 0 (`out/main/index.js`, `out/preload/index.js`, `out/renderer/index.html` + assets)
- `git status --short` -> project untracked (`?? ./`); unrelated parent file deletion `D ../count_atoms.py` untouched.

## Results
- SEC-01: PASS — hardened `webPreferences` asserted by `tests/unit/core/windowSecurity.test.ts`; runtime integration/E2E evidence deferred to G3.
- SEC-02: PASS — custom protocol/no `file://`, window-open deny, and external navigation deny inspected and unit-tested; packaged E2E evidence deferred to G3.
- SEC-03: PASS — exact production CSP asserted by `tests/unit/core/rendererSecurityStatic.test.ts`; built HTML inspected.
- SEC-04: PASS — exact preload surface asserted by `tests/unit/core/preloadSurface.test.ts`; no raw Electron/Node primitives exposed; runtime E2E evidence deferred to G3.
- SEC-05: PASS — main-frame requirement and sender origin/webContentsId checks implemented and unit-tested, including subframe rejection via `installIpc`.
- SEC-06: PASS — strict Zod envelope and payload schemas, unknown-key rejection, invalid payload tests.
- SEC-07: PASS — normalized errors returned from IPC pipeline and redaction tests pass; full cross-IPC integration evidence deferred to G2/G3.
- SEC-10: PASS — renderer static import scan passes; typecheck/lint/build pass without Node access in renderer.
- TEST-01: PASS — all unit tests offline; no live NCBI network access.

## Gate decision
PASS

## Next action
Advance to Stage 2 — Core + UI, delegated in parallel to `core-engineer` and `ui-engineer` on non-overlapping paths.
