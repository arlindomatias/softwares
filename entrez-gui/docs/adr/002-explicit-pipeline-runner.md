# ADR-002: Explicit process pipeline runner instead of a shell pipeline

Status: Accepted in Stage 0.

## Context

EDirect documentation uses Unix pipes such as `esearch ... | efetch ...`. Free Command must support pipes, but the project forbids shell execution, string-interpolated commands, and uncontrolled process trees. Shell pipelines also make per-stage exit codes, cancellation, and output caps difficult to enforce.

## Decision

The core pipeline planner emits ordered spawn plans. The main-process runner spawns every stage with `shell: false`, connects adjacent stages with Node stream piping, feeds request stdin only to the first stage, captures final stdout, aggregates stage-indexed stderr, and waits for all stage exits. Cancellation and deadlines abort every stage in the group; output caps terminate the pipeline as soon as a limit is exceeded.

## Consequences

- No shell expansion, globbing, redirection, substitution, or external command string exists.
- Stage outcomes and partial output are available for normalized errors.
- More runner code is required, and backpressure must be verified in tests.
- Windows wrapper stages still use ADR-001; stream piping remains owned by Node, not `cmd.exe`.

## Verification

Criteria EXEC-08 through EXEC-13 and FREE-09 in `docs/acceptance.md`.
