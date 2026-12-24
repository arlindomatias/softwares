# ADR-004: Secrets use Electron `safeStorage` with memory-only fallback

Status: Accepted in Stage 0.

## Context

NCBI API key and email improve rate-limit behavior but are personal credentials. They must never appear in settings files, logs, exports, error details, or renderer state. Linux may have no usable secret service, and `safeStorage` can report a weak fallback backend.

## Decision

Secret values are encrypted with Electron `safeStorage` and written only to `secrets.bin`. Version caveat: the installed Electron exposes the synchronous `encryptString` / `decryptString` methods (not `encryptStringAsync` / `decryptStringAsync`); the main-process `SecretsBackend` methods remain asynchronous (`Promise`-based) and wrap those synchronous calls, so the IPC and storage contract is independent of the Electron API version. The renderer receives `SecretStatus` booleans and the backend label, never the values. Values are decrypted in main only to inject the child-process environment overlay. If encryption is unavailable or the Linux backend is the weak plaintext fallback, secrets are kept in memory for the session and `persisted: false` is reported. There is no plaintext file fallback.

## Consequences

- Settings and history import/export can be shared without leaking credentials.
- macOS requires consistent code signing for stable Keychain behavior; Windows uses DPAPI semantics; Linux behavior depends on the desktop secret service.
- A session-only secret disappears on restart, which is an explicit security trade-off.
- The `SecretsBackend` interface stays `Promise`-based even though the installed Electron `safeStorage` calls are synchronous; a future Electron version with `encryptStringAsync` / `decryptStringAsync` must not require a contract change.
- Redaction tests must use sentinel values and scan logs, IPC results, progress events, errors, and exports.

## Verification

Criteria SEC-08, SEC-09, SEC-13, SETTINGS-01, and EXPORT-02 in `docs/acceptance.md`.
