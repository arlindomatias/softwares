# Nativefy implementation guide for agents

This guide applies to future implementation within the Nativefy project. The current package is planning-only.

1. Read [PLANNING.md](PLANNING.md), [ROADMAP.md](ROADMAP.md), [REQUIREMENTS.md](docs/REQUIREMENTS.md) and the relevant feature document. Select one unblocked [NAT task](docs/DEVELOPMENT_PLAN.md) in the authorized milestone. Respect explicit scope changes from the maintainer.
2. State the acceptance test and inspect the existing implementation before editing. Preserve unrelated work. Keep identifiers, comments, UI and documentation in English.
3. Follow the [architecture](docs/ARCHITECTURE.md). Prefer Rust and existing engines. Record reasons, license, native requirements and cost before adding dependencies. Introduce modules only when needed.
4. Use synthetic or cleared fixtures. Protect originals, unsaved buffers, credentials and document privacy. Avoid real provider spending, publication and external uploads unless explicitly authorized. Review [security](docs/SECURITY.md) before adding I/O.
5. Add regression coverage and execute the applicable [tests](docs/TESTING.md). Once a Rust workspace exists, run these checks from its root.

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
cargo build --workspace --release
```

6. Run relevant desktop, packaging or benchmark checks separately. Hardware and compositor claims require evidence on the specified targets. If a check cannot run, record the exact gap and leave the affected acceptance item open.
7. Update the task checklist and feature documents with verified results. Preserve task IDs. Record significant decisions with context, alternatives, consequences and evidence. Report changed files, tests, failures and remaining risks. Never imply a later feature shipped because a prototype passed.

Use GitHub for collaboration when authorized. CI and release automation remain optional. This guide does not authorize creating a repository, publishing assets or sending messages.
