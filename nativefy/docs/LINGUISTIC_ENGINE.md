# Offline analysis contract

[Plan](../PLANNING.md) · [Evaluation](TESTING.md)

Ship both en-US and en-GB dictionaries inside the base installation. One selected dialect controls spelling, ranking and consistency. Default proposal is en-US with a visible selector. No download or API key is required.

## From text to a finding

1. Identify editable prose and preserve offsets. Skip URLs, email, paths, code including Markdown fences, HTML tags, recognized names, acronyms, numeric quantities and units, emoji, camelCase, snake_case and identifiable non-English passages. Use language confidence at passage level. Leave ambiguous short passages unclassified. Allow manual exclusion. Protect structural markup first.
2. Tokenize with case, apostrophes, morphology and sentence context intact. Check active general, specialist and personal lexicons. Personal words suppress spelling alerts only. Keep case-sensitive scientific forms distinct.
3. Invoke Harper's supported rules and inventory coverage against the table below. Fill gaps through additional existing engines or small auditable rules. Run optional offline n-gram or compact neural scorers only when installed and enabled. Record per-model memory and quality deltas. No local generative AI.
4. Rank up to five distinct replacements by contextual fit when available, dialect, morphology, edit distance and frequency. Retain original capitalization where appropriate. Prefer abstention when candidates are weak.
5. Return document and revision, rule ID and version, source range and expected text, category, confidence band, explanation in English, ranked edits and safety flags. Deduplicate identical edits. Display conflicting alternatives together. Do not chain overlapping fixes.

The first adapter covers only part of this flow. See [HARPER_AUDIT.md](HARPER_AUDIT.md#adapter-nat-008) for what it skips and misses. It has no scorer and no sentence review.

## Coverage inventory

| Group | Required behavior | Positive fixture | Control or caveat |
|---|---|---|---|
| Mechanics | Spelling, capitalization, punctuation, spacing, repetitions, apostrophes | “i dont recieve  it ,today.” | Preserve quoted identifiers and intentional “had had”. |
| Agreement | Subject and verb, articles, plurals, pronouns | “She go”, “a apple”, “childs”, “Me went” | Test “a university” and “an hour”. |
| Verb and phrase choice | Tenses, prepositions, comparatives | “have went”, “depend of”, “more better” | Require context for variants with legitimate meanings. |
| Lexical context | Homophones and easily confused words | “Their going home”, “an adverse affect on survival” | Compare “flat affect” in clinical prose. |
| Sentence review | Double negatives, fragments and redundancy | “I don't know nothing”, “return back” | Treat register, headings and quotations carefully. |
| Regional consistency | Mixed spellings | “colour” with “color” | Never automatically rewrite names or quoted titles. |

Track each individual capability as supported, partial or missing for each dialect. MVP enables only validated engine rules. Target the entire inventory over later releases. No assumption of full grammatical coverage.

## User control

Conservative is the proposed default. It shows validated high-confidence rules. Balanced adds probable alerts with uncertainty labels. Strict adds tentative review items. Rule-level confidence starts from held-out evidence, never a fabricated probability. Lower confidence if domain or context is outside validation.

**Decision, 2026-12-28.** No rule has reached High yet, so Conservative would show nothing. The MVP shows Probable findings, labels them as probable and accepts them one at a time. It offers no Fix all or autocorrect. Rigor levels arrive with NAT-014. See the [language report](LANGUAGE_REPORT.md).

**Decision, 2026-12-29.** Four rules are High in their plain cases: repeated words, double spaces, a blank before a comma, and a or an. See the [safe rules report](SAFE_RULES_REPORT.md). Substitutions are High because the user chose them. Balanced stays the default, since Conservative would hide spelling. Autocorrect is limited to substitutions. Alternative: run the four rules while typing. That needs Harper on the window thread, so it was left out.

Offer Accept, Ignore once, Ignore all in this document, Disable rule, Add word and dictionary removal. Bind one-time ignores to an occurrence until edited. Reapply document ignores only in that buffer. Provide user-managed literal substitutions and enable/disable per rule. Personal dictionary import/export is excluded.

Each alert explains the rule locally. Example for “The results indicates” — “The plural subject ‘results’ takes ‘indicate’.” Fix all previews current, nonoverlapping high-confidence safe edits, applies them in reverse offset order and supports one-step undo. Keep contextual, scientific, protected and AI proposals manual. Optional autocorrect starts off and acts only on validated safe completed tokens. Undo suppresses immediate reapplication.

## Incremental correctness

NAT-010 implements a simpler rule. Blocks end at blank lines and the cache is keyed by block content. See [the design](ARCHITECTURE.md#incremental-analysis). No document wide rule exists yet. The items below apply when one does.

Expand dirty sentences at punctuation changes. Invalidate through matching Markdown fences or TeX boundaries when parser state changes. Recompute affected abbreviation, terminology and regional indexes across the document. If dependency scope is unknown, fall back to a full scan. Compare incremental and full finding sets in randomized edit traces.
