# Requirements and traceability

[Plan](../PLANNING.md) · References point to the [implementation backlog](DEVELOPMENT_PLAN.md) and [test matrix](TESTING.md). All rows describe planned behavior.

| ID | Requirement | Tasks | Evidence |
|---|---|---|---|
| R01 | Free MIT original code, Rust/Iced, audited resource rights, GitHub and manual release path | NAT-001–003, 013, 019, 033 | License inventory, T01 |
| R02 | Offline US and UK English, validated grammar, ranked alternatives and explanations | NAT-002, 008, 021 | Held-out language report |
| R03 | Personal terms without import/export, ignores, three rigor levels, substitutions and safe batch editing | NAT-007–008, 011, 014 | T02–03 |
| R04 | One editor, optional last-file reopen, TXT/Markdown save, backups and no stored drafts | NAT-007, 009, 011 | T01–05 |
| R05 | English themes, interactive underlines, cards, configurable debounce, full editing controls | NAT-003, 010–011, 015 | T02, T15 |
| R06 | Resident on demand, no login startup, configurable close, single instance and power mode | NAT-004, 016 | T04, T08, T14 |
| R07 | Shortcut menu, independent Quick Review, exclusions, rich replacement and copy fallback | NAT-017–018, 029, 032 | T04, T08 |
| R08 | Manual resources and updates, subject vocabulary, optional offline scorers and declarative extensions | NAT-019–022 | T11–12, T14 |
| R09 | Seven profiles, scientific conventions and journal guides | NAT-020–021, 031 | T10 and profile fixtures |
| R10 | Quick Import, preserved DOCX/ODT, Word outputs and linked TeX | NAT-005, 023–026 | T05–07 |
| R11 | External user-funded AI, explicit actions, monthly history and inline protected review | NAT-028–029 | T09–10 |
| R12 | Basic counts, full metrics and local PDF/Markdown reports | NAT-011, 030 | T13 |
| R13 | Strict offline, secure keys, private diagnostics and validated inputs | NAT-012, 019, 023, 028 | T11–12 |
| R14 | Ubuntu GNOME and Plasma, Windows 10 and 11, desktop file actions and native packaging | NAT-013, 027, 032–033 | Platform matrix |
| R15 | Measurable precision, latency, RAM, idle CPU and reproducible release checks | NAT-008, 010, 013, 016, 022, 033 | Language report, T14 |
| R16 | Later CLI with machine-readable results | NAT-034 | GUI parity fixtures |

## Decision rules

Apply a user's explicit local-only setting before any online action. Keep the original file intact when fidelity cannot be established. Protect an unsaved buffer before processing a second launch. When an optional pack is absent, explain which checks are unavailable and continue with the installed baseline. A capability remains unverified until its recorded evidence covers the intended environment.
