# ADR-007: Bounded main-side result cache for export and history save

Status: Accepted in Stage 0.

## Context

IPC request payloads are capped at 256 KiB, but command results may contain up to 32 MiB of stdout and 4 MiB of stderr. Asking the renderer to send the full result back for export would duplicate large data, increase IPC pressure, and create path-trust problems.

## Decision

Main keeps a bounded in-memory cache of the three most recent command results, limited to 64 MiB total. `export:save` and history raw snapshot requests reference a `resultId`; main opens the native save dialog, writes the file, and returns only the chosen path and byte count. Renderer-supplied file paths are rejected.

## Consequences

- Export works for large results without inflating request payloads.
- Cached results are volatile; history persistence uses explicit, capped raw snapshots.
- Cache eviction must be deterministic, and export of an evicted ID returns `NOT_FOUND`.
- Memory use is bounded and included in diagnostics via `AppStatus`.

## Verification

Criteria SEC-11, EXPORT-01, EXPORT-02, and HISTORY-03 in `docs/acceptance.md`.
