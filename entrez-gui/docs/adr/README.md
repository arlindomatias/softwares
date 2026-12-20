# Architecture Decision Records

This directory records non-obvious decisions for `entrez-gui`. Each ADR is immutable after acceptance; a superseding ADR must reference the one it replaces.

| ADR | Title | Status |
|---|---|---|
| [ADR-001](001-windows-script-wrappers.md) | Windows `.cmd`/`.bat` execution without `shell: true` | Accepted in Stage 0 |
| [ADR-002](002-explicit-pipeline-runner.md) | Explicit process pipeline runner instead of a shell pipeline | Accepted in Stage 0 |
| [ADR-003](003-free-command-grammar.md) | Free Command grammar is deliberately narrower than structured requests | Accepted in Stage 0 |
| [ADR-004](004-safe-storage-secrets.md) | Secrets use Electron `safeStorage` with memory-only fallback | Accepted in Stage 0 |
| [ADR-005](005-custom-protocol-csp.md) | Custom application protocol and strict production CSP | Accepted in Stage 0 |
| [ADR-006](006-edirect-flag-adapter.md) | Centralized EDirect flag adapter verified against pinned help output | Accepted in Stage 0 |
| [ADR-007](007-result-cache-for-export.md) | Bounded main-side result cache for export and history save | Accepted in Stage 0 |
| [ADR-008](008-nquire-search.md) | Search uses one direct ESearch request through `nquire` | Accepted on 2026-12-20 |
| [ADR-009](009-run-from-source.md) | The app runs from source, without installers | Accepted on 2026-12-20 |
