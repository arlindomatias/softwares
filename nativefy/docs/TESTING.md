# Verification strategy

[Plan](../PLANNING.md) · [Budgets](PERFORMANCE.md) · [Tasks](DEVELOPMENT_PLAN.md)

## Linguistic validation

Build licensed or synthetic fixtures with stable IDs, dialect, domain, profile, expected range, acceptable corrections, valid variants, annotator decision and explanation. Include clean controls, ambiguous cases, academic and biomedical English, non-native writing, common Brazilian Portuguese transfer errors and regressions. Separate tuning and held-out documents by source. Keep provider and patient content out of fixtures.

Have qualified reviewers adjudicate ambiguous and specialist cases. Label context-dependent advice separately. Match alerts one-to-one by category and annotated range, with equivalent boundaries declared in advance. Duplicate unmatched alerts count as false positives. For false-positive rate define negative units ahead of time, such as error-free sentences per category.

| Metric | Definition |
|---|---|
| Precision | True alerts divided by all emitted alerts |
| Recall | Matched annotated errors divided by all annotated errors |
| F0.5 | 1.25 × precision × recall / (0.25 × precision + recall) |
| Top-1 and Top-5 accuracy | Fraction of matched correctable findings with an accepted edit in the first one or five positions, counting missing candidates as misses |
| False-positive rate | Negative units incorrectly flagged divided by all negative units |

Aim for **at least 95% precision per high-confidence category**. Split by dialect and report biomedical results separately. Publish support counts, confidence intervals, missed errors and no-alert cases. Example: 96 correct alerts out of 100 yield 96% observed precision. With 120 annotated errors recall is 80%. This is an illustration only. Zero alerts do not establish precision. Withhold the high-confidence designation when sample support is inadequate or precision misses target. Review recall regressions before promotion.

## Regression matrix

| ID | Scenario | Pass condition |
|---|---|---|
| T01 | Fresh offline installation on GNOME and Plasma | Both dialects work without a key or download. Local settings survive restart. |
| T02 | Emoji, combining accents, mixed line endings, wrapped text, IME and rapid edits | Correct source highlighted. Stale results never apply. Incremental findings equal full scan. |
| T03 | Markdown fences, links, code and mixed prose | Protected content unchanged after single and bulk edits. Undo restores exact source. |
| T04 | Dirty editor plus second activation or quick selection | No silent loss. Quick Review never replaces the editor buffer. |
| T05 | Read-only target, full disk, changed source, alias, failed backup or interrupted save | Original remains accessible or verified backup recovery is available. No false success. |
| T06 | DOCX fields, existing revisions, split runs, comments, equations and ODT styles | Compare unchanged parts and expected XML edits. Reopen in native editors. Accept/reject exported revisions and refresh references. |
| T07 | TeX cycles, missing include, external path, math and macros | No execution or out-of-root reads. Verify mapped edits and partial-failure recovery. |
| T08 | Portal denial, shortcut collision, absent tray, locked controls, changed focus and clipboard | Correct fallback, no unintended capture or replacement and no lost newer clipboard data. |
| T09 | Mock provider, no network, cost race, unknown rates, timeout and stale response | Only explicit requests, warning for unknown rates, no automatic retries or stale changes. |
| T10 | Altered dosage, sign, confidence interval, gene name, negation or causal claim | Protected changes blocked or flagged for semantic review. No silent acceptance. |
| T11 | Corrupt packs, oversized documents, locked store and diagnostic markers | Safe refusal, prior pack retained and content-free diagnostics. |
| T12 | Offline switch during downloads, startup, idle, AI, updates and helper actions | No new outbound attempts in strict mode. Queued work cancelled. |
| T13 | PDF and Markdown reports, zero-word document, scientific terms and Unicode | Reconciled metrics, no invalid arithmetic, local rendering and readable output. |
| T14 | Cold and warm runs, power saving, resource eviction | Record all relevant budgets, idle wakeups and quality deltas. |
| T15 | Keyboard-only navigation, screen reader, color accessibility and themes | Every core decision reachable with an understandable label. |

Use unit tests for pure contracts, fixture and property tests for transformations, integration tests for storage and mock adapters, and real desktop sessions for OS claims. Record version, command or manual steps, expected and observed result and limitations. Skipped checks remain unverified.
