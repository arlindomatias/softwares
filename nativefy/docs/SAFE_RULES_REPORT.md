# Safe rules report (NAT-014)

[Language report](LANGUAGE_REPORT.md) · [Real prose](PROSE_REPORT.md) · [Script](../crates/nativefy-engine/eval/high.py)

Measured on 2026-12-29 with Harper 3.2.0 in en-US. It asks which rules Fix all may apply.

## Method

- Texts are PLOS abstracts from July to December 2023 and old Wikinews articles. All are CC BY.
- They are new to this project. They are not stored here.
- One half served for tuning. The other half was reserved.
- The script puts known errors into the texts, at most two per text and rule.
- A repair counts only if the first suggestion restores the exact text.
- The same rules also ran on the untouched texts.

A rule is High if both hold on the reserved half:

- the Wilson 95% lower bound of exact repairs is at least 95%;
- at most one High finding per 25,000 words of published text is wrong.

The first bound was set before any run. The second first counted every finding. Tuning showed that most were real errors, so it now counts wrong ones. That change came before the reserved run.

## Result

The reserved half has 184,855 words. It allows seven wrong findings per rule.

| Rule | Injected | High findings on them | Exact first repair | Lower bound | On published text | Wrong |
|---|---:|---:|---:|---:|---:|---:|
| RepeatedWords | 1,140 | 689 | 689 | 99.4% | 3 | 3 |
| Spaces | 1,140 | 1,140 | 1,140 | 99.7% | 33 | 0 |
| CommaFixes | 1,115 | 1,114 | 1,114 | 99.7% | 0 | 0 |
| AnA | 1,048 | 1,040 | 1,040 | 99.6% | 4 | 1 |

All four are High. The wrong ones were:

- `in in-depth interviews`, which is right;
- the species `loa loa` and `Vulpes vulpes`;
- `on a either a continuous`, where neither article helps.

RepeatedWords then became stricter. It now leaves capitalized pairs inside a sentence and words before a hyphen to the user. A second run left only `loa loa`. The other numbers stayed the same.

## Only plain cases are High

`is_unproven` in `noise.rs` keeps other cases Probable:

- an article before an acronym, a letter or a word under three letters;
- runs of three or more spaces, which may align columns;
- blanks at the start or end of a line;
- a missing blank after a comma.

## Not High

- SentenceCapitalization fired 16 times on 185,301 tuning words, often after abbreviations.
- PronounVerbAgreement repaired 41 of 65 errors.
- CapitalizePersonalPronouns had six examples, too few to judge.
- OrthographicConsistency was tested on place and calendar names only.
- Spelling still flags scientific terms.

## Limits

- Injected errors are simpler than real ones.
- An AI agent read the published findings. No qualified reviewer did.
- British English was not run apart. These four rules do not depend on it.
- Two spaces after a full stop can be a style. Turn the rule off then.
