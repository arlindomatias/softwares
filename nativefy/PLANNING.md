# Nativefy | Product and engineering plan

**Planning only · English desktop application · Ubuntu 26.04 first · MIT for original code**

Nativefy helps researchers revise English manuscripts locally. Its first release should let a user disconnect from the internet, open a Markdown draft, review an explained correction, accept it and save with a backup. No account, API key or first-run download should be necessary.

**Start with [NAT-001 in the development backlog](docs/DEVELOPMENT_PLAN.md).** Read the [agent guide](AGENTS.md) first. The [roadmap](ROADMAP.md) separates the MVP from later capabilities. This package contains specifications only. No application, benchmark result or installer exists in this delivery.

## Product decisions

| Decision | Commitment |
|---|---|
| Audience | Biomedical researchers first. General English stays usable without specialist packs. |
| Priority | Precision, speed, low RAM, privacy, compatibility, visual polish, then feature count. Mandatory data safeguards apply at every level. |
| Distribution | Permanently free, no ads or premium tier. Ubuntu x86_64 .deb for GNOME and KDE Plasma, then Windows 10 and 11 x86_64 .exe. GitHub is the planned home. |
| Stack | Rust and Iced. Prefer Harper with audited existing resources. Bundle US and UK English. |
| Network | All core editing and language analysis work offline. Optional manual downloads and explicitly requested remote AI use separate controls. |
| Scope | One directly edited document, a detached import mode and an independent quick selection buffer. Continuous checking only inside Nativefy. |
| Quality | Aim for ≥95% precision per high-confidence category. Measure warm 1,000-word analysis against <250 ms and unloaded standby against ≤25 MB. These are targets. |

## What v0.1.0 must demonstrate

1. Install the .deb on clean Ubuntu systems running GNOME and Plasma. Disconnect and launch into an empty English editor. Switch System, Light and Dark themes.
2. Open a UTF-8 TXT or Markdown file or paste text. Choose American or British English. Verify that code and links stay protected.
3. Edit a sentence. After a configurable 400 ms pause, receive local spelling and validated grammar findings without blocking input. Open an explanation via underline and panel.
4. Accept a correction, undo it, ignore another and add a technical term. Switch dialect and verify that stale suggestions disappear. Inspect basic counts.
5. Save As a separate file. Edit and Save over it with a verified backup. Reopen and verify content and preferences. Repeat with an external file conflict.
6. Record reproducible language metrics, resource measurements, remaining coverage gaps and packaging results. No marketing performance claim precedes evidence.

The MVP includes only engine-supported validated grammar. External menus, full rich files, downloadable terminology, generative AI, reports, Windows and CLI ship later. Early experiments address their risk without expanding the first release.

## Key design trade-offs

- **Standby and speed.** Load engines on demand. Measure first-use delay separately from warm analysis. Optimize resident memory without discarding an unsaved document.
- **Precision and breadth.** Keep uncertain suggestions out of automatic edits. Measure missed errors alongside false alarms. Degrade to a smaller verified rule set when necessary.
- **Document integrity.** Editing a structured file requires reversible source mapping. Offer read-only extraction when a write cannot preserve the document.
- **Desktop compatibility.** Ctrl+Alt+A opens Nativefy's own menu. Selection access, menu placement and replacement each depend on platform capabilities. Manual copy remains available.
- **External AI.** The user selects an API and model. Unknown pricing produces a warning and cannot guarantee a spending ceiling. Local classifiers remain optional and separate.
- **Licensing.** Retain MIT for original work. Record distinct upstream terms and attribution. Harper's declared Apache-2.0 license makes it a candidate pending a resource and dependency audit.

## Reading map

| Question | Source of detail |
|---|---|
| Who uses Nativefy and what can they accomplish? | [Product](docs/PRODUCT.md) |
| Which features are required and when? | [Requirements](docs/REQUIREMENTS.md) and [roadmap](ROADMAP.md) |
| Where do services and data live? | [Architecture](docs/ARCHITECTURE.md) |
| How do local rules and profiles work? | [Linguistic engine](docs/LINGUISTIC_ENGINE.md) and [scientific writing](docs/SCIENTIFIC_WRITING.md) |
| What may leave the device? | [Security](docs/SECURITY.md) and [AI integration](docs/AI_INTEGRATION.md) |
| How are files and selections protected? | [Document handling](docs/DOCUMENT_HANDLING.md) and [platform integration](docs/PLATFORM_INTEGRATION.md) |
| What does the reviewer see? | [UI and UX](docs/UI_UX.md) |
| What evidence supports a release? | [Testing](docs/TESTING.md), [performance](docs/PERFORMANCE.md) and [dependency evidence](docs/DEPENDENCIES.md) |
| How should implementation proceed? | [Development tasks](docs/DEVELOPMENT_PLAN.md), [agent guide](AGENTS.md) and [contribution guide](CONTRIBUTING.md) |

## Planning assumptions to validate

Proposed defaults include en-US, Conservative rigor and the General profile with Biomedical offered prominently. Quick Import reuses the single editor slot with dirty-work protection. Proposed release numbers after v0.1.0, benchmark sampling conventions and internal crate boundaries are adjustable after evidence. GitHub automation remains optional. No repository creation, external publication or licensing sign-off is included.
