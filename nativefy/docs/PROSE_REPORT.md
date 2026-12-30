# Real prose report (NAT-008)

[Synthetic set](LANGUAGE_REPORT.md) · [Method](TESTING.md) · [Script](../crates/nativefy-engine/eval/prose.py)

Measured on 2026-12-29 with Harper 3.2.0. It asks two questions. How often does Nativefy interrupt correct text? How many typos does it find?

## Texts

| Set | Source | License | Tuning half | Held-out half |
|---|---|---|---:|---:|
| Abstracts | Six PLOS journals, March to June 2023 | CC BY | 71,933 words | 73,192 words |
| News | Recent Wikinews articles | CC BY | 23,102 words | 27,124 words |
| Typos | Wikipedia's list of common misspellings, placed in both sets | CC BY-SA | 1,579 typos | 1,554 typos |

- Halves are split by article and by misspelling.
- The texts are not stored here. The script fetches them again.
- Wikinews returns newer articles later, so its numbers will move.

## Alerts on published text

Held-out half, per 1,000 words. Regional alerts, such as `behaviour` in American, are counted apart.

| Set | Dialect | Before | After | Regional, after |
|---|---|---:|---:|---:|
| Abstracts | en-US | 38.4 | 12.2 | 2.7 |
| Abstracts | en-GB | 38.4 | 12.2 | 1.3 |
| News | en-US | 33.4 | 8.5 | 2.1 |
| News | en-GB | 33.4 | 8.5 | 1.3 |

Most are false alarms, but not all. News has 43 real double spaces, or 1.6 per 1,000 words. No person judged each alert.

## Typos found

| Held-out half, en-US | Before | After |
|---|---:|---:|
| Found | 1541/1554 = 99.2% | 1535/1554 = 98.8% |
| Right word first | 81.5% | 81.4% |
| Right word in five | 94.5% | 94.1% |

en-GB also found 1541 before and 1535 after.

The list holds typos that became known words only by chance. Real-word errors, such as `their` for `there`, are not measured here.

## What changed

`noise.rs` drops an alert when:

- a spelling has no suggestion within two edits;
- a capitalized word inside a sentence is no close typo of a known word;
- it is an initial, a species name after one, or common Latin such as `in vivo`;
- a known word follows a prefix, as in `seroprevalence`;
- a grammar rule misreads `effects`, `a hearing`, `(i)`, `spp.` or `polymerase I`;
- the article before an acronym is already right.

It also fixes the suggestion `AN` for `A`.

## Costs

- An unknown word far from every known word is no longer reported.
- Most misspelled names are no longer reported.
- `affect` after `to` is no longer checked.

## Limits

- The held-out half was measured once. Two cases were then refined: prefixes and `may effect`. The tables show the result after that.
- The first held-out result was 98.1% found, with 12.1 and 8.4 alerts.
- Published text can still hold errors.
- Grammar recall was not measured on real prose.
- The Cambridge W&I and LOCNESS corpora have human corrections. Their licenses limit use to non-commercial work. They were downloaded, not used, and deleted.

## Next

Most remaining alerts in abstracts are scientific terms, such as `plasmid` and `epitope`. The [Biomedical Core pack](BIOMEDICAL_PACK.md) covers most of them.
