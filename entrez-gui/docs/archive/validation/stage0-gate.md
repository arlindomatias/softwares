# Stage 0 Gate Validation

- Date: 2026-12-16
- Gate: G0 — Specification
- Owner: `architect`
- Validator: `orchestrator`

## Files inspected
- `docs/architecture.md` (420 lines)
- `docs/contracts.md` (868 lines)
- `docs/acceptance.md` (227 lines)
- `docs/adr/README.md`
- `docs/adr/001-windows-script-wrappers.md`
- `docs/adr/002-explicit-pipeline-runner.md`
- `docs/adr/003-free-command-grammar.md`
- `docs/adr/004-safe-storage-secrets.md`
- `docs/adr/005-custom-protocol-csp.md`
- `docs/adr/006-edirect-flag-adapter.md`
- `docs/adr/007-result-cache-for-export.md`
- `.opencode/agents/core-engineer.md` (permission fix)

## Checks performed
- All required docs and ADRs exist.
- Heading and exported-type inspection covers stack, module boundaries, IPC/security, EDirect execution, Free Command grammar, functional flows, persistence, failure modes, contracts, acceptance criteria, fixtures, live smoke, and evidence template.
- English-only scan over `docs/**/*.md` returned no accented Latin words, CJK characters, or Portuguese markers.
- Fixed two consistency defects found during gate review via `architect`:
  - `BinarySource` corrected from `ediRectHome` to `edirectHome` in `docs/contracts.md`.
  - `SEC-01` evidence corrected from unowned `tests/unit/main/**` to `tests/integration/**`, `tests/e2e/**` in `docs/acceptance.md`.
- Fixed an agent permission gap: added `resources/**` write permission to `.opencode/agents/core-engineer.md` to match `AGENTS.md` ownership and architecture.

## Results
- SPEC-01: PASS — three specification docs exist and are English-only.
- SPEC-02: PASS — checked limits, channel names, error codes, binary aliases, contract types, and acceptance evidence paths against `docs/contracts.md`/ownership; two mismatches found and corrected.
- SPEC-03: PASS — ADRs 001–007 exist and are indexed in `docs/adr/README.md`.
- Scope coverage: PASS — search, summary, fetch, links, epost/NCBI history, local history, XML tree/table/raw, Free Command, settings/diagnostics, export, packaging, offline tests, opt-in live smoke.
- Security baseline: PASS — `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, custom protocol, CSP, payload validation, allowlisted argv-only execution, no `shell: true`, no secret exposure.

## Gate decision
PASS

## Next action
Advance to Stage 1 — Foundation, delegated to `core-engineer`.
