//! Scores the adapter on a fixture file and prints a Markdown report.
//!
//! cargo run --release -p nativefy-engine --example evaluate -- heldout > docs/LANGUAGE_REPORT.md

use std::collections::BTreeMap;
use std::ops::Range;

use nativefy_core::{Category, Confidence, Document, Finding};
use nativefy_engine::{Analyzer, Dialect};

const CATEGORIES: [(&str, Category); 6] = [
    ("mech", Category::Mechanics),
    ("agr", Category::Agreement),
    ("verb", Category::VerbAndPhrase),
    ("lex", Category::LexicalContext),
    ("sent", Category::SentenceReview),
    ("reg", Category::RegionalConsistency),
];

struct Annotation {
    range: Range<usize>,
    fixes: Vec<String>,
    categories: Vec<Category>,
}

struct Unit {
    id: String,
    dialects: Vec<Dialect>,
    domain: String,
    text: String,
    annotations: Vec<Annotation>,
}

/// `[[wrong=>fix/fix@category,category]]` marks one error.
fn parse(line: &str) -> Unit {
    let fields: Vec<_> = line.split('\t').collect();
    let [id, dialect, domain, _profile, marked, _note] = fields[..] else {
        panic!("six fields expected: {line}");
    };
    let (mut text, mut annotations, mut rest) = (String::new(), Vec::new(), marked);
    while let Some(start) = rest.find("[[") {
        text.push_str(&rest[..start]);
        let end = start + rest[start..].find("]]").expect("closing brackets");
        let (wrong, tail) = rest[start + 2..end].split_once("=>").expect("=>");
        let (fixes, categories) = tail.rsplit_once('@').expect("@");
        annotations.push(Annotation {
            range: text.len()..text.len() + wrong.len(),
            fixes: fixes.split('/').map(str::to_owned).collect(),
            categories: categories
                .split(',')
                .map(|name| CATEGORIES.iter().find(|c| c.0 == name).expect(name).1)
                .collect(),
        });
        text.push_str(wrong);
        rest = &rest[end + 2..];
    }
    text.push_str(rest);
    Unit {
        id: id.to_owned(),
        dialects: match dialect {
            "us" => vec![Dialect::American],
            "gb" => vec![Dialect::British],
            "both" => vec![Dialect::American, Dialect::British],
            other => panic!("dialect {other}"),
        },
        domain: domain.to_owned(),
        text,
        annotations,
    }
}

struct Outcome<'a> {
    unit: &'a Unit,
    findings: Vec<Finding>,
    /// Annotation index for each finding.
    matched: Vec<Option<usize>>,
}

fn run<'a>(analyzer: &mut Analyzer, unit: &'a Unit) -> Outcome<'a> {
    let document = Document::new(unit.text.as_str());
    let whole = 0..unit.text.len();
    let findings = analyzer.analyze(&document.snapshot(), std::slice::from_ref(&whole));
    let mut taken = vec![false; unit.annotations.len()];
    let matched = findings
        .iter()
        .map(|f| {
            let found = unit.annotations.iter().enumerate().position(|(i, a)| {
                !taken[i]
                    && a.categories.contains(&f.category)
                    && f.range.start < a.range.end
                    && a.range.start < f.range.end
            })?;
            taken[found] = true;
            Some(found)
        })
        .collect();
    Outcome {
        unit,
        findings,
        matched,
    }
}

fn replaced(text: &str, range: &Range<usize>, new: &str) -> String {
    format!("{}{new}{}", &text[..range.start], &text[range.end..])
}

/// Rank of the first replacement that gives an accepted sentence.
fn rank(unit: &Unit, finding: &Finding, annotation: &Annotation) -> Option<usize> {
    let accepted: Vec<_> = annotation
        .fixes
        .iter()
        .map(|fix| replaced(&unit.text, &annotation.range, fix))
        .collect();
    finding
        .replacements
        .iter()
        .position(|new| accepted.contains(&replaced(&unit.text, &finding.range, new)))
}

/// Wilson 95% interval.
fn wilson(hits: usize, total: usize) -> (f64, f64) {
    let (n, z) = (total as f64, 1.96_f64);
    let p = hits as f64 / n;
    let centre = p + z * z / (2.0 * n);
    let spread = z * (p * (1.0 - p) / n + z * z / (4.0 * n * n)).sqrt();
    let scale = 1.0 + z * z / n;
    (
        ((centre - spread) / scale).max(0.0),
        ((centre + spread) / scale).min(1.0),
    )
}

fn share(hits: usize, total: usize) -> String {
    if total == 0 {
        return "-".to_owned();
    }
    let (low, high) = wilson(hits, total);
    format!(
        "{hits}/{total} = {:.0}% [{:.0}, {:.0}]",
        100.0 * hits as f64 / total as f64,
        100.0 * low,
        100.0 * high
    )
}

fn f_half(tp: usize, alerts: usize, errors: usize) -> String {
    if alerts == 0 || errors == 0 || tp == 0 {
        return "-".to_owned();
    }
    let (p, r) = (tp as f64 / alerts as f64, tp as f64 / errors as f64);
    format!("{:.2}", 1.25 * p * r / (0.25 * p + r))
}

#[derive(Default)]
struct Count {
    alerts: usize,
    tp: usize,
    errors: usize,
    negatives: usize,
    flagged: usize,
}

/// Category counts over the units the filter keeps.
fn categories(outcomes: &[Outcome], keep: impl Fn(&Unit) -> bool) -> Vec<(&'static str, Count)> {
    let mut rows: Vec<_> = CATEGORIES.iter().map(|c| (c.0, Count::default())).collect();
    let mut all = Count::default();
    for o in outcomes.iter().filter(|o| keep(o.unit)) {
        for ((_, category), (_, row)) in CATEGORIES.iter().zip(&mut rows) {
            // An error with two acceptable categories counts in the one that matched.
            for (i, a) in o.unit.annotations.iter().enumerate() {
                let found = o
                    .findings
                    .iter()
                    .zip(&o.matched)
                    .find(|(_, m)| **m == Some(i));
                let owner = found.map_or(a.categories[0], |(f, _)| f.category);
                row.errors += usize::from(owner == *category);
            }
            let negative = !o
                .unit
                .annotations
                .iter()
                .any(|a| a.categories.contains(category));
            let mut wrong = false;
            for (f, m) in o.findings.iter().zip(&o.matched) {
                if f.category == *category {
                    row.alerts += 1;
                    row.tp += usize::from(m.is_some());
                    wrong |= m.is_none();
                }
            }
            row.negatives += usize::from(negative);
            row.flagged += usize::from(negative && wrong);
        }
        let clean = o.unit.annotations.is_empty();
        all.errors += o.unit.annotations.len();
        all.alerts += o.findings.len();
        all.tp += o.matched.iter().flatten().count();
        all.negatives += usize::from(clean);
        all.flagged += usize::from(clean && !o.findings.is_empty());
    }
    rows.push(("all", all));
    rows
}

fn table(title: &str, rows: &[(&str, Count)]) {
    println!("\n### {title}\n");
    println!("| Category | Errors | Alerts | Precision | Recall | F0.5 | False positive rate |");
    println!("|---|---:|---:|---|---|---:|---|");
    for (name, c) in rows {
        println!(
            "| {name} | {} | {} | {} | {} | {} | {} |",
            c.errors,
            c.alerts,
            share(c.tp, c.alerts),
            share(c.tp, c.errors),
            f_half(c.tp, c.alerts, c.errors),
            share(c.flagged, c.negatives),
        );
    }
}

fn report(units: &[Unit], dialect: Dialect) {
    let name = match dialect {
        Dialect::American => "en-US",
        Dialect::British => "en-GB",
    };
    let mut analyzer = Analyzer::new(dialect);
    let outcomes: Vec<_> = units
        .iter()
        .filter(|u| u.dialects.contains(&dialect))
        .map(|u| run(&mut analyzer, u))
        .collect();
    let clean = outcomes.iter().filter(|o| o.unit.annotations.is_empty());
    println!("\n## {name}");
    println!(
        "\n{} units, {} of them clean, {} annotated errors.",
        outcomes.len(),
        clean.clone().count(),
        outcomes
            .iter()
            .map(|o| o.unit.annotations.len())
            .sum::<usize>()
    );

    let (mut correctable, mut first, mut any, mut located, mut errors) = (0, 0, 0, 0, 0);
    for o in &outcomes {
        for (f, m) in o.findings.iter().zip(&o.matched) {
            let Some(i) = *m else { continue };
            correctable += 1;
            let at = rank(o.unit, f, &o.unit.annotations[i]);
            first += usize::from(at == Some(0));
            any += usize::from(at.is_some());
        }
        for a in &o.unit.annotations {
            errors += 1;
            located += usize::from(
                o.findings
                    .iter()
                    .any(|f| f.range.start < a.range.end && a.range.start < f.range.end),
            );
        }
    }
    println!(
        "\n- Top-1 accuracy on matched alerts: {}",
        share(first, correctable)
    );
    println!(
        "- Top-5 accuracy on matched alerts: {}",
        share(any, correctable)
    );
    println!(
        "- Errors with any alert on them, any category: {}",
        share(located, errors)
    );
    let high = outcomes
        .iter()
        .flat_map(|o| &o.findings)
        .filter(|f| f.confidence == Confidence::High)
        .count();
    println!("- Alerts marked High: {high}");

    table("By category", &categories(&outcomes, |_| true));
    for domain in ["general", "academic", "biomedical", "ptbr"] {
        let rows = categories(&outcomes, |u| u.domain == domain);
        table(&format!("Domain: {domain}"), &rows[6..]);
    }

    let mut rules: BTreeMap<&str, Count> = BTreeMap::new();
    let negatives = clean.clone().count();
    for o in &outcomes {
        for (f, m) in o.findings.iter().zip(&o.matched) {
            let row = rules.entry(&f.rule).or_default();
            row.alerts += 1;
            row.tp += usize::from(m.is_some());
        }
    }
    for o in clean {
        let mut fired: Vec<_> = o.findings.iter().map(|f| f.rule.as_str()).collect();
        fired.sort();
        fired.dedup();
        for rule in fired {
            rules.entry(rule).or_default().flagged += 1;
        }
    }
    println!("\n### By rule\n");
    println!("| Rule | Alerts | True | Precision | False positive rate on clean units |");
    println!("|---|---:|---:|---|---|");
    for (rule, c) in &rules {
        println!(
            "| {rule} | {} | {} | {} | {} |",
            c.alerts,
            c.tp,
            share(c.tp, c.alerts),
            share(c.flagged, negatives)
        );
    }

    println!("\n### Unmatched alerts\n");
    for o in &outcomes {
        for (f, m) in o.findings.iter().zip(&o.matched) {
            if m.is_none() {
                println!(
                    "- {} {}: `{}` on \u{201c}{}\u{201d}",
                    o.unit.id, f.rule, f.expected, o.unit.text
                );
            }
        }
    }
    println!("\n### Missed errors\n");
    let missed: Vec<String> = outcomes
        .iter()
        .flat_map(|o| {
            o.unit
                .annotations
                .iter()
                .enumerate()
                .filter(|(i, _)| !o.matched.contains(&Some(*i)))
                .map(|(_, a)| format!("{} `{}`", o.unit.id, &o.unit.text[a.range.clone()]))
        })
        .collect();
    println!("{}.", missed.join(", "));
}

const INTRO: &str = "# Language report (NAT-008)

[Plan](../PLANNING.md) \u{b7} [Method](TESTING.md) \u{b7} [Engine](LINGUISTIC_ENGINE.md)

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
- The set is now seen. Use a new one to judge later rule changes.";

fn main() {
    let set = std::env::args()
        .nth(1)
        .unwrap_or_else(|| "tuning".to_owned());
    let path = format!("{}/eval/{set}.tsv", env!("CARGO_MANIFEST_DIR"));
    let file = std::fs::read_to_string(&path).expect("fixture file");
    let units: Vec<_> = file
        .lines()
        .filter(|line| !line.starts_with('#'))
        .map(parse)
        .collect();
    println!("{INTRO}");
    println!("\nFixture set: `crates/nativefy-engine/eval/{set}.tsv`.");
    for dialect in [Dialect::American, Dialect::British] {
        report(&units, dialect);
    }
}
