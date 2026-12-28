//! NAT-002 probes of the full curated Harper, without the adapter.
//! A few synthetic sentences, not a precision measurement.

use std::ops::Range;

use harper_core::linting::{LintGroup, Suggestion};
use harper_core::parsers::PlainEnglish;
use harper_core::spell::FstDictionary;
use harper_core::{Dialect, Document};
use nativefy_core::OffsetIndex;

const DIALECTS: [Dialect; 2] = [Dialect::American, Dialect::British];

#[derive(Debug)]
struct Finding {
    rule: String,
    range: Range<usize>,
    replacements: Vec<String>,
}

fn check(text: &str, dialect: Dialect) -> Vec<Finding> {
    let dictionary = FstDictionary::curated();
    let document = Document::new(text, &PlainEnglish, &dictionary);
    let mut group = LintGroup::new_curated(dictionary, dialect);
    let offsets = OffsetIndex::new(text);
    let mut findings = Vec::new();
    for (rule, lints) in group.organized_lints(&document) {
        for lint in lints {
            let flagged: String = lint
                .span
                .get_content(document.get_source())
                .iter()
                .collect();
            findings.push(Finding {
                rule: rule.clone(),
                range: offsets
                    .byte_range(lint.span.start..lint.span.end)
                    .expect("span inside the text"),
                replacements: lint
                    .suggestions
                    .iter()
                    .map(|s| match s {
                        Suggestion::ReplaceWith(new) => new.iter().collect(),
                        Suggestion::InsertAfter(new) => {
                            flagged.clone() + &new.iter().collect::<String>()
                        }
                        Suggestion::Remove => String::new(),
                    })
                    .collect(),
            });
        }
    }
    findings.sort_by_key(|f| f.range.start);
    findings
}

fn flagged(text: &str, dialect: Dialect) -> Vec<(String, String)> {
    check(text, dialect)
        .into_iter()
        .map(|f| (f.rule, text[f.range].to_string()))
        .collect()
}

fn assert_flagged(text: &str, dialect: Dialect, expected: &[(&str, &str)]) {
    let expected: Vec<_> = expected
        .iter()
        .map(|(rule, span)| (rule.to_string(), span.to_string()))
        .collect();
    assert_eq!(flagged(text, dialect), expected, "{dialect:?}: {text}");
}

#[test]
fn spelling_contrasts_in_both_directions() {
    let pairs = [
        ("colour", "color"),
        ("neighbour", "neighbor"),
        ("centre", "center"),
        ("behaviour", "behavior"),
    ];
    for (british, american) in pairs {
        for (dialect, wrong, right) in [
            (Dialect::American, british, american),
            (Dialect::British, american, british),
        ] {
            let text = format!("We saw the word {wrong} in the report.");
            let findings = check(&text, dialect);
            assert_eq!(findings.len(), 1, "{dialect:?}: {findings:?}");
            assert_eq!(findings[0].rule, "SpellCheck");
            assert_eq!(&text[findings[0].range.clone()], wrong);
            assert_eq!(findings[0].replacements[0], right);

            let text = format!("We saw the word {right} in the report.");
            assert_flagged(&text, dialect, &[]);
        }
    }
}

// British also accepts -ize and -yze. Only American flags the other spelling.
#[test]
fn ise_spellings_are_flagged_in_american_only() {
    for (british, american) in [("organised", "organized"), ("analysed", "analyzed")] {
        let text = format!("We {british} the data.");
        assert_flagged(&text, Dialect::American, &[("SpellCheck", british)]);
        assert_eq!(check(&text, Dialect::American)[0].replacements[0], american);
        assert_flagged(&text, Dialect::British, &[]);
        for dialect in DIALECTS {
            assert_flagged(&format!("We {american} the data."), dialect, &[]);
        }
    }
}

#[test]
fn clean_controls_have_no_findings() {
    let american = [
        "The color of the sample did not change.",
        "We analyzed the data at the research center.",
        "My neighbor organized a small meeting.",
        "She goes to the laboratory every morning.",
        "We visited a university for an hour.",
    ];
    let british = [
        "The colour of the sample did not change.",
        "We analysed the data at the research centre.",
        "My neighbour organised a small meeting.",
        "She goes to the laboratory every morning.",
        "We visited a university for an hour.",
    ];
    for (dialect, texts) in DIALECTS.into_iter().zip([american, british]) {
        for text in texts {
            assert_flagged(text, dialect, &[]);
        }
    }
}

#[test]
fn grammar_rules_work_in_both_dialects() {
    for dialect in DIALECTS {
        assert_flagged(
            "She go to the laboratory.",
            dialect,
            &[("PronounVerbAgreement", "go")],
        );
        assert_flagged("We saw a apple.", dialect, &[("AnA", "a")]);
        assert_eq!(
            check("She go to the laboratory.", dialect)[0].replacements,
            ["goes"]
        );
    }
}

#[test]
fn character_spans_become_byte_ranges() {
    let text = "Na\u{ef}ve caf\u{e9} owners \u{1f389} recieve the parcel.";
    for dialect in DIALECTS {
        let findings = check(text, dialect);
        assert_eq!(findings.len(), 1, "{findings:?}");
        assert_eq!(findings[0].range, 25..32);
        assert_eq!(&text[findings[0].range.clone()], "recieve");
    }
}

// Real Harper 3.2.0 behavior that Nativefy does not want. A failure here after
// an upgrade means docs/HARPER_AUDIT.md must be updated.
#[test]
fn known_misses() {
    for dialect in DIALECTS {
        for text in [
            "Me went to the office.",
            "Their going home.",
            "I don't know nothing.",
            "Please return back tomorrow.",
            "Because the sample.",
            "The results indicates a trend.",
            // Found again only if the trained models return.
            "The dog wagged it's tail.",
            "The report is finished now. it was sent to the team yesterday.",
        ] {
            assert_flagged(text, dialect, &[]);
        }
    }
}

#[test]
fn known_false_positives() {
    for dialect in DIALECTS {
        assert_flagged(
            "She had had enough.",
            dialect,
            &[("RepeatedWords", "had had")],
        );
        assert_flagged(
            "The patient had a flat affect.",
            dialect,
            &[("NounVerbConfusion", "affect")],
        );
        for text in [
            "The file \"recieve_data\" is open.",
            "Run `recieve()` now.",
            // A later @ on the line defeats the URL skip.
            "See https://example.org/recieve and mail a.b@example.org today.",
        ] {
            assert_flagged(text, dialect, &[("SpellCheck", "recieve")]);
        }
        // Decomposed accents split a word.
        assert_flagged(
            "The nai\u{308}ve method works.",
            dialect,
            &[("SpellCheck", "nai"), ("SpellCheck", "ve")],
        );
    }
    assert_flagged(
        "He said \"Color Purple\" is a title.",
        Dialect::British,
        &[("SpellCheck", "Color")],
    );
}
