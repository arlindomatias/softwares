# Language report (NAT-008)

[Plan](../PLANNING.md) · [Method](TESTING.md) · [Engine](LINGUISTIC_ENGINE.md)

First run on 2026-12-28. Rerun on 2026-12-29 with the noise filters.
Generated, do not edit by hand. Real prose is in [PROSE_REPORT.md](PROSE_REPORT.md).

```sh
cargo run --release -p nativefy-engine --example evaluate -- heldout > docs/LANGUAGE_REPORT.md
```

## Limits

- An AI agent wrote the fixtures. No qualified reviewer annotated them.
- The held-out set is not independent. The same agent built the adapter.
- The agent had read the Harper audit probes before writing it.
- It was written before any engine run on it. Nothing was tuned on it.
- The allowlist came from `eval/tuning.tsv` alone.
- The noise filters came from real prose. This set was already seen then.
- Units are single short sentences. Real documents differ.
- Support is very small. Read the intervals, not the percentages.
- Each dialect is scored apart. Shared sentences are not extra evidence.

## Method

An alert matches an error when the category is accepted and ranges overlap.
Matching is one to one. Other alerts are false positives.
A negative unit for a category has no error of that category.
Top-1 and Top-5 compare the whole corrected sentence.
Brackets give the Wilson 95% interval in percent.

## Verdict

This set makes no rule High. Its support is too small.
Four rules are High through [separate evidence](SAFE_RULES_REPORT.md).
An unbroken run needs 73 correct alerts to put the lower bound at 95%.
No rule here comes near that.

Read after the run, with no change to rules or fixtures:

- Every false alarm is from spelling.
- Biomedical text fares worst. No specialist dictionary is loaded yet.
- `favorite` in H091 is a fixture mistake. It is American spelling.
- It still counts as a false alarm in en-GB.
- Homophones, word choice, fragments and redundancy are mostly or fully missed.
- The set is now seen. Use a new one to judge later rule changes.

Fixture set: `crates/nativefy-engine/eval/heldout.tsv`.

## en-US

138 units, 39 of them clean, 99 annotated errors.

- Top-1 accuracy on matched alerts: 62/64 = 97% [89, 99]
- Top-5 accuracy on matched alerts: 62/64 = 97% [89, 99]
- Errors with any alert on them, any category: 64/99 = 65% [55, 73]
- Alerts marked High: 9

### By category

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| mech | 36 | 36 | 33/36 = 92% [78, 97] | 33/36 = 92% [78, 97] | 0.92 | 3/94 = 3% [1, 9] |
| agr | 20 | 13 | 13/13 = 100% [77, 100] | 13/20 = 65% [43, 82] | 0.90 | 0/118 = 0% [0, 3] |
| verb | 21 | 11 | 11/11 = 100% [74, 100] | 11/21 = 52% [32, 72] | 0.85 | 0/116 = 0% [0, 3] |
| lex | 11 | 3 | 3/3 = 100% [44, 100] | 3/11 = 27% [10, 57] | 0.65 | 0/121 = 0% [0, 3] |
| sent | 7 | 0 | - | 0/7 = 0% [0, 35] | - | 0/131 = 0% [0, 3] |
| reg | 4 | 4 | 4/4 = 100% [51, 100] | 4/4 = 100% [51, 100] | 1.00 | 0/134 = 0% [0, 3] |
| all | 99 | 67 | 64/67 = 96% [88, 98] | 64/99 = 65% [55, 73] | 0.87 | 3/39 = 8% [3, 20] |

### Domain: general

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| all | 64 | 44 | 42/44 = 95% [85, 99] | 42/64 = 66% [53, 76] | 0.88 | 2/26 = 8% [2, 24] |

### Domain: academic

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| all | 7 | 6 | 6/6 = 100% [61, 100] | 6/7 = 86% [49, 97] | 0.97 | 0/4 = 0% [0, 49] |

### Domain: biomedical

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| all | 10 | 8 | 7/8 = 88% [53, 98] | 7/10 = 70% [40, 89] | 0.83 | 1/9 = 11% [2, 44] |

### Domain: ptbr

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| all | 18 | 9 | 9/9 = 100% [70, 100] | 9/18 = 50% [29, 71] | 0.83 | - |

### By rule

| Rule | Alerts | True | Precision | False positive rate on clean units |
|---|---:|---:|---|---|
| AdjectiveDoubleDegree | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| AnA | 5 | 5 | 5/5 = 100% [57, 100] | 0/39 = 0% [0, 9] |
| ArriveTo | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| Cant | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| CapitalizePersonalPronouns | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| CommaFixes | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| DependOf | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| DidPast | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| GoodAt | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| InterestedIn | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| MassNouns | 3 | 3 | 3/3 = 100% [44, 100] | 0/39 = 0% [0, 9] |
| ModalOf | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| NounVerbConfusion | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| OrthographicConsistency | 4 | 4 | 4/4 = 100% [51, 100] | 0/39 = 0% [0, 9] |
| PronounInflectionBe | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| PronounVerbAgreement | 3 | 3 | 3/3 = 100% [44, 100] | 0/39 = 0% [0, 9] |
| RegularIrregulars | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| RepeatedWords | 3 | 3 | 3/3 = 100% [44, 100] | 0/39 = 0% [0, 9] |
| SentenceCapitalization | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| SimplePastToPastParticiple | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| Spaces | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| SpellCheck | 25 | 22 | 22/25 = 88% [70, 96] | 3/39 = 8% [3, 20] |
| ThenThan | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |

### Unmatched alerts

- H119 SpellCheck: `Oliveira` on “Dr. Oliveira and Mr. Nakamura will attend.”
- H126 SpellCheck: `crème` on “The café on the corner serves a fine crème brûlée.”
- H136 SpellCheck: `coli` on “Escherichia coli was cultured on agar plates.”

### Missed errors

H020 `the`, H034 `Its`, H035 `it's`, H040 `are`, H041 `plays`, H042 `is`, H043 `have`, H049 `Me and him`, H052 `ate`, H054 `goes`, H055 `comes`, H060 `with`, H064 `have 30 years`, H065 `explain me`, H066 `make a question`, H067 `Is`, H068 `since`, H069 `In the last years`, H070 `assist`, H071 `pretend`, H072 `Their`, H073 `your`, H074 `to`, H076 `loose`, H077 `affect`, H080 `breathe`, H081 `no`, H082 `nobody`, H083 `Although the weather was bad.`, H084 `repeat again`, H085 `collaborate together`, H086 `final end`, H099 `was`, H100 `were`, H101 `have showed`.

## en-GB

138 units, 39 of them clean, 99 annotated errors.

- Top-1 accuracy on matched alerts: 61/63 = 97% [89, 99]
- Top-5 accuracy on matched alerts: 61/63 = 97% [89, 99]
- Errors with any alert on them, any category: 63/99 = 64% [54, 72]
- Alerts marked High: 9

### By category

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| mech | 37 | 36 | 33/36 = 92% [78, 97] | 33/37 = 89% [75, 96] | 0.91 | 3/94 = 3% [1, 9] |
| agr | 20 | 13 | 13/13 = 100% [77, 100] | 13/20 = 65% [43, 82] | 0.90 | 0/118 = 0% [0, 3] |
| verb | 21 | 11 | 11/11 = 100% [74, 100] | 11/21 = 52% [32, 72] | 0.85 | 0/116 = 0% [0, 3] |
| lex | 11 | 3 | 3/3 = 100% [44, 100] | 3/11 = 27% [10, 57] | 0.65 | 0/121 = 0% [0, 3] |
| sent | 7 | 0 | - | 0/7 = 0% [0, 35] | - | 0/131 = 0% [0, 3] |
| reg | 3 | 4 | 3/4 = 75% [30, 95] | 3/3 = 100% [44, 100] | 0.79 | 0/134 = 0% [0, 3] |
| all | 99 | 67 | 63/67 = 94% [86, 98] | 63/99 = 64% [54, 72] | 0.86 | 3/39 = 8% [3, 20] |

### Domain: general

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| all | 64 | 45 | 42/45 = 93% [82, 98] | 42/64 = 66% [53, 76] | 0.86 | 2/26 = 8% [2, 24] |

### Domain: academic

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| all | 7 | 6 | 6/6 = 100% [61, 100] | 6/7 = 86% [49, 97] | 0.97 | 0/4 = 0% [0, 49] |

### Domain: biomedical

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| all | 10 | 7 | 6/7 = 86% [49, 97] | 6/10 = 60% [31, 83] | 0.79 | 1/9 = 11% [2, 44] |

### Domain: ptbr

| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |
|---|---:|---:|---|---|---:|---|
| all | 18 | 9 | 9/9 = 100% [70, 100] | 9/18 = 50% [29, 71] | 0.83 | - |

### By rule

| Rule | Alerts | True | Precision | False positive rate on clean units |
|---|---:|---:|---|---|
| AdjectiveDoubleDegree | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| AnA | 5 | 5 | 5/5 = 100% [57, 100] | 0/39 = 0% [0, 9] |
| ArriveTo | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| Cant | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| CapitalizePersonalPronouns | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| CommaFixes | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| DependOf | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| DidPast | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| GoodAt | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| InterestedIn | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| MassNouns | 3 | 3 | 3/3 = 100% [44, 100] | 0/39 = 0% [0, 9] |
| ModalOf | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| NounVerbConfusion | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| OrthographicConsistency | 4 | 4 | 4/4 = 100% [51, 100] | 0/39 = 0% [0, 9] |
| PronounInflectionBe | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| PronounVerbAgreement | 3 | 3 | 3/3 = 100% [44, 100] | 0/39 = 0% [0, 9] |
| RegularIrregulars | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| RepeatedWords | 3 | 3 | 3/3 = 100% [44, 100] | 0/39 = 0% [0, 9] |
| SentenceCapitalization | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |
| SimplePastToPastParticiple | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| Spaces | 2 | 2 | 2/2 = 100% [34, 100] | 0/39 = 0% [0, 9] |
| SpellCheck | 25 | 21 | 21/25 = 84% [65, 94] | 3/39 = 8% [3, 20] |
| ThenThan | 1 | 1 | 1/1 = 100% [21, 100] | 0/39 = 0% [0, 9] |

### Unmatched alerts

- H091 SpellCheck: `favorite` on “My favorite flavor is mint.”
- H119 SpellCheck: `Oliveira` on “Dr. Oliveira and Mr. Nakamura will attend.”
- H126 SpellCheck: `crème` on “The café on the corner serves a fine crème brûlée.”
- H136 SpellCheck: `coli` on “Escherichia coli was cultured on agar plates.”

### Missed errors

H020 `the`, H034 `Its`, H035 `it's`, H040 `are`, H041 `plays`, H042 `is`, H043 `have`, H049 `Me and him`, H052 `ate`, H054 `goes`, H055 `comes`, H060 `with`, H064 `have 30 years`, H065 `explain me`, H066 `make a question`, H067 `Is`, H068 `since`, H069 `In the last years`, H070 `assist`, H071 `pretend`, H072 `Their`, H073 `your`, H074 `to`, H076 `loose`, H077 `affect`, H080 `breathe`, H081 `no`, H082 `nobody`, H083 `Although the weather was bad.`, H084 `repeat again`, H085 `collaborate together`, H086 `final end`, H094 `hemoglobin`, H099 `was`, H100 `were`, H101 `have showed`.
