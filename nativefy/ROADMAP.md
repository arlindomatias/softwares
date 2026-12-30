# Release sequence

[Central plan](PLANNING.md) · [Task checklists](docs/DEVELOPMENT_PLAN.md)

The MVP scope is agreed. Later version numbers are planning suggestions. The team can split a milestone when only part of its evidence is ready. No dates are assumed.

| Milestone | Tasks | User-visible exit condition |
|---|---|---|
| v0.1.0 · Ubuntu MVP | NAT-001–013 | Install the .deb and complete the offline TXT/Markdown review and backup walkthrough on GNOME and KDE Plasma. |
| v0.2 · Desktop | NAT-014–018 | Edit comfortably, invoke Quick Review and safely copy or replace in verified applications. |
| v0.3 · Research | NAT-019–022 | Install vetted subject packs, switch profiles, use validated scientific checks and compare optional offline analysis. |
| v0.4 · Documents | NAT-023–027 | Extract text safely, edit verified DOCX, ODT and TeX structures and export Word review decisions. |
| v0.5 · AI | NAT-028–029 | Request a provider review, inspect inline changes and see usage and budget warnings. |
| v0.6 · Reports | NAT-030–031 | Review calibrated statistics and editorial conventions and export PDF or Markdown. |
| v0.7 · Windows | NAT-032–033 | Install an .exe on Windows 10 and 11 and review through verified desktop adapters. |
| Later · CLI | NAT-034 | Reuse local checks and explicit output workflows from the terminal. |

## Next release

Decided by the maintainer on 2026-12-30: the next release waits until Nativefy opens Word documents. Later that day the maintainer chose to wait for both NAT-023 and NAT-024. They come before NAT-020 to NAT-022. Both are built. A check in Microsoft Word is open. No 0.2.1 is planned, so the logout warning waits too.

## Release discipline

Use the [test matrix](docs/TESTING.md) at each step. Record supported combinations, missing evidence, failed targets and a recovery procedure. A data-loss defect, unconsented network transmission, incompatible redistribution terms or unsafe write blocks the affected release path. When a performance target is missed, report the measured gap and prioritize remediation. Never describe an unmeasured goal as achieved.

Revisit a release boundary when a prototype exposes constraints. For example, a working DOCX extractor can ship independently while a failing citation-preservation test keeps direct saving disabled for affected structures.
