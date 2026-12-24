# ADR-003: Free Command grammar is deliberately narrower than structured requests

Status: Accepted in Stage 0.

## Context

Direct argv spawning would make many shell metacharacters harmless because no shell interprets them. However, Windows wrapper mode introduces `cmd.exe`, and auditable previews require a small, stable token grammar. The product also needs a hard boundary between powerful structured requests and a user-entered command box.

## Decision

Free Command accepts only the seven allowlisted executables, unquoted pipe separators, and a restricted token alphabet. It rejects `&`, `%`, `$`, `!`, `^`, backtick, `;`, `<`, `>`, parentheses, braces, unquoted glob characters, backslash escapes, newlines, and NUL. `xtract` options that read files, write files, execute programs, or fetch URLs are always rejected. Limits are fixed at 4,096 characters, 8 stages, 64 tokens per stage, and 512 characters per token. Structured Search still accepts rich Entrez queries because those values are passed as single argv elements through a typed builder.

## Consequences

- Injection vectors have one canonical rejection point with positional errors.
- Commands preview exactly what will be executed, and dry-run never spawns.
- Some valid Entrez query syntax (for example, parenthesized Boolean terms) and `xtract` variable references using `&` are unavailable in Free Command. Users can use the structured views for those cases; no other UI path exposes arbitrary `xtract` flags.
- The grammar is intentionally stricter than the OS shell; expanding it requires a new ADR and new injection tests.

## Verification

Criteria FREE-01 through FREE-10 in `docs/acceptance.md`.
