# ADR-001: Windows `.cmd`/`.bat` execution without `shell: true`

Status: Accepted in Stage 0.

## Context

Node.js cannot launch Windows `.cmd` or `.bat` files with `execFile` and cannot reliably launch them with `spawn` while `shell` is false. Node documentation recommends invoking `cmd.exe` directly when wrappers are unavoidable. The project rules forbid `shell: true`, string-interpolated commands, and shell interpretation of user input, while still requiring discovery of `.exe`, `.cmd`, and `.bat` candidates.

## Decision

1. `<tool>.exe` is always preferred and is spawned directly with an argv array and `shell: false`.
2. If no `.exe` exists and `settings.allowWindowsScriptWrappers` is true (default), `.cmd`/`.bat` candidates may be used through one narrow launcher adapter.
3. The adapter spawns a fixed interpreter path (`ComSpec`, validated with a `cmd.exe` fallback) with a fixed leading argument array and a tested quoting function applied to already-validated tokens. No user string is concatenated into a command string, and `shell: true` is never used.
4. Tokens reaching the adapter must pass the Free Command/domain validation rules, including rejection of `&`, `%`, `!`, `^`, redirection characters, substitution patterns, NUL, and newlines.
5. Diagnostics labels the selected kind as `cmd` or `bat` and shows the redacted path. Users can disable wrappers in hardened environments, causing `UNSUPPORTED_BINARY_TYPE` rather than silent fallback.

## Consequences

- Real Windows EDirect installations that ship wrappers work without requiring a shell command string in product code.
- The cmd launcher remains security-sensitive and is covered by dedicated unit and integration tests.
- Advanced `xtract` syntax that needs rejected characters is not available in Free Command on any platform; the structured feature flows do not expose arbitrary `xtract` flags.
- flags and paths are quoted in one place only; review must verify no other module builds a command line.

## Verification

Criteria SEC-06, EXEC-03, EXEC-04, EXEC-06, and PLAT-03 in `docs/acceptance.md`.
