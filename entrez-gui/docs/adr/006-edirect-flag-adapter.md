# ADR-006: Centralized EDirect flag adapter verified against pinned help output

Status: Accepted in Stage 0.

## Context

Entrez Direct versions can differ in accepted flags and stdin conventions. Duplicating flag knowledge across UI, core, and tests would cause drift and could produce invalid or unsafe command lines. The specification must be implementation-ready without assuming every installed version is identical.

## Decision

One core adapter module owns the mapping from typed request fields and Free Command option tokens to EDirect flags, including epost's newline-delimited stdin form. The pinned version's `-help` output for all seven tools is captured as a fixture. Unit tests assert that every emitted flag appears in the relevant help fixture and that unknown flags fail closed. Domain request types never accept raw flag strings.

## Consequences

- Version drift is detected by a fixture test instead of by a production failure.
- Upgrading EDirect requires updating help fixtures and the adapter in the same change.
- The app does not attempt to discover arbitrary new flags at runtime.
- A version that lacks a required flag produces a normalized error rather than a malformed pipeline.

## Verification

Criteria EXEC-06, FETCH-04, SUMMARY-02, PLAT-06, and LIVE-01 in `docs/acceptance.md`.
