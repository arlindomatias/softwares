//! The contract of the adapter on synthetic text.

use nativefy_core::{Category, Confidence, Document, EditError, Finding, Protection};
use nativefy_engine::{
    Analyzer, Dialect, Rigor, SUBSTITUTION, Substitution, capabilities, rules, substitution_before,
};

const DIALECTS: [Dialect; 2] = [Dialect::American, Dialect::British];

fn analyze(analyzer: &mut Analyzer, text: &str) -> Vec<Finding> {
    let document = Document::new(text);
    analyzer.analyze(&document.snapshot(), std::slice::from_ref(&(0..text.len())))
}

fn flagged(text: &str, dialect: Dialect) -> Vec<String> {
    analyze(&mut Analyzer::new(dialect), text)
        .into_iter()
        .map(|f| {
            assert_eq!(&text[f.range.clone()], f.expected);
            f.expected
        })
        .collect()
}

#[track_caller]
fn assert_flagged(text: &str, expected: &[&str]) {
    for dialect in DIALECTS {
        assert_eq!(flagged(text, dialect), expected, "{dialect:?}: {text:?}");
    }
}

#[test]
fn nothing_loads_without_text() {
    let mut analyzer = Analyzer::new(Dialect::American);
    assert!(analyze(&mut analyzer, "").is_empty());
    assert!(analyze(&mut analyzer, " \n\n ").is_empty());
    assert!(!analyzer.is_loaded());

    assert_eq!(analyze(&mut analyzer, "We recieve it.").len(), 1);
    assert!(analyzer.is_loaded());
    analyzer.release();
    assert!(!analyzer.is_loaded());
    assert_eq!(analyze(&mut analyzer, "We recieve it.").len(), 1);
}

#[test]
fn a_finding_carries_the_core_fields() {
    let text = "She go to the laboratory.";
    let document = Document::new(text);
    let findings = Analyzer::new(Dialect::American)
        .analyze(&document.snapshot(), std::slice::from_ref(&(0..text.len())));
    let [finding] = &findings[..] else {
        panic!("{findings:?}");
    };
    assert_eq!(finding.document, document.id());
    assert_eq!(finding.revision, document.revision());
    assert_eq!(finding.generation, document.generation());
    assert_eq!(finding.rule, "PronounVerbAgreement");
    assert_eq!(finding.rule_version, "3.2.0");
    assert_eq!(finding.category, Category::Agreement);
    assert_eq!(finding.range, 4..6);
    assert_eq!(finding.replacements, ["goes"]);
    assert!(!finding.explanation.is_empty());
    assert_eq!(finding.confidence, Confidence::Probable);
    assert!(finding.manual_only);
}

/// The texts of the findings that Fix all may change.
fn high(text: &str) -> Vec<String> {
    let mut all: Vec<Vec<String>> = DIALECTS
        .iter()
        .map(|&dialect| {
            analyze(&mut Analyzer::new(dialect), text)
                .into_iter()
                .filter(|f| {
                    assert_eq!(f.manual_only, f.confidence < Confidence::High);
                    !f.manual_only
                })
                .map(|f| f.expected)
                .collect()
        })
        .collect();
    assert_eq!(all[0], all[1]);
    all.remove(0)
}

#[test]
fn only_plain_cases_of_the_proven_rules_are_high() {
    for (text, expected) in [
        (
            "We saw the the cell  and a apple , too.",
            &["the the", "  ", "a", " "][..],
        ),
        ("The the cell grew.", &["The the"]),
        ("A apple fell.", &["A"]),
        // A person decides about names, acronyms, letters and columns.
        ("We heard Duran Duran and five Vulpes vulpes.", &[]),
        ("They took part in in-depth interviews.", &[]),
        ("He used a MRI scan.", &[]),
        ("Patients in arm A and arm B recovered.", &[]),
        ("The value    of it is low.", &[]),
        ("We know f(x,y) and f(x , y) well.", &[]),
        // Other rules stay manual.
        ("i dont recieve it and she go home.", &[]),
    ] {
        assert_eq!(high(text), expected, "{text}");
    }
}

#[test]
fn rigor_shows_more_or_less() {
    let count = |rigor, text: &str| {
        let mut analyzer = Analyzer::new(Dialect::American);
        analyzer.set_rigor(rigor);
        let found = analyze(&mut analyzer, text);
        found.into_iter().map(|f| f.confidence).collect::<Vec<_>>()
    };
    use Confidence::{High, Probable, Tentative};
    let text = "We recieve the the cell by seroprevalence.";
    assert_eq!(count(Rigor::Conservative, text), [High]);
    assert_eq!(count(Rigor::Balanced, text), [Probable, High]);
    assert_eq!(count(Rigor::Strict, text), [Probable, High, Tentative]);
}

#[test]
fn a_disabled_rule_reports_nothing_and_others_still_do() {
    let mut analyzer = Analyzer::new(Dialect::American);
    let text = "We recieve the the cell.";
    for rule in rules() {
        analyzer.set_disabled_rules([rule.name]);
        let found = analyze(&mut analyzer, text);
        assert!(found.iter().all(|f| f.rule != rule.name), "{}", rule.name);
        let hidden = usize::from(["SpellCheck", "RepeatedWords"].contains(&rule.name));
        assert_eq!(found.len(), 2 - hidden, "{}", rule.name);
    }
    analyzer.set_disabled_rules(rules().iter().map(|rule| rule.name));
    assert!(analyze(&mut analyzer, "She go to a apple , i dont recieve  it.").is_empty());
}

fn pair(from: &str, to: &str) -> Substitution {
    Substitution {
        from: from.into(),
        to: to.into(),
    }
}

#[test]
fn substitutions_are_literal_whole_and_spare_machine_text() {
    let mut analyzer = Analyzer::new(Dialect::American);
    analyzer.set_disabled_rules(rules().iter().map(|rule| rule.name));
    analyzer.set_substitutions(&[
        pair("covid19", "COVID-19"),
        pair("teh", "the"),
        pair("in vitro", "in glass"),
        pair("cafe\u{301}", "coffee"),
    ]);
    for (text, expected) in [
        ("See teh cell, (teh) \u{201c}teh\u{201d}.", &["teh"; 3][..]),
        ("Teh tehe ateh cells.", &[]),
        ("See `teh` at http://a.org/teh/x and teh/teh/b.txt.", &[]),
        ("New covid19 cases.", &["covid19"]),
        ("New covid19x cases.", &[]),
        ("Grown in vitro only.", &["in vitro"]),
        // Both sides are compared in NFC.
        ("A caf\u{e9} here.", &["caf\u{e9}"]),
    ] {
        let found = analyze(&mut analyzer, text);
        let texts: Vec<_> = found.iter().map(|f| f.expected.as_str()).collect();
        assert_eq!(texts, expected, "{text}");
        assert!(
            found
                .iter()
                .all(|f| f.rule == SUBSTITUTION && !f.manual_only)
        );
    }
    // The choice of the user comes before other rules on the same word.
    let mut analyzer = Analyzer::new(Dialect::American);
    analyzer.set_substitutions(&[pair("recieve", "obtain")]);
    let found = analyze(&mut analyzer, "We recieve it.");
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].replacements, ["obtain"]);
}

#[test]
fn unusable_substitutions_are_refused() {
    for (from, to) in [
        ("", "x"),
        (" a", "x"),
        ("a\nb", "x"),
        ("a", "x\ty"),
        ("TB", "tuberculosis (TB)"),
        ("a", "a"),
    ] {
        assert!(pair(from, to).problem().is_some(), "{from} {to}");
        let mut analyzer = Analyzer::new(Dialect::American);
        analyzer.set_substitutions(&[pair(from, to)]);
        assert!(analyze(&mut analyzer, "We saw a TB case.").is_empty());
    }
    assert!(pair("very", "").problem().is_none());
    assert!(pair("teh", "tehran").problem().is_none());
}

#[test]
fn a_finished_word_is_substituted_only_in_prose() {
    let text = "See teh cell.\n\nRun teh now, teh";
    let snapshot = Document::new(text).snapshot();
    let list = [pair("teh", "the"), pair("now, teh", "later")];
    let at = |prose: &[std::ops::Range<usize>], end| {
        substitution_before(&snapshot, prose, end, &list).map(|p| (p.range, p.replacement))
    };
    let whole = std::slice::from_ref(&(0..text.len())).to_vec();
    assert_eq!(at(&whole, 7), Some((4..7, "the".into())));
    assert_eq!(at(&whole, 6), None);
    // The longest one wins.
    assert_eq!(at(&whole, text.len()), Some((23..31, "later".into())));
    let hidden = [0..4, 7..text.len()];
    assert_eq!(at(&hidden, 7), None);
}

#[test]
fn replacements_are_few_distinct_and_keep_capitals() {
    let findings = analyze(&mut Analyzer::new(Dialect::American), "Recieve the childs.");
    let [verb, noun] = &findings[..] else {
        panic!("{findings:?}");
    };
    assert_eq!(verb.replacements[0], "Receive");
    // Two rules report one range. The specific one leads.
    assert_eq!(noun.rule, "RegularIrregulars");
    assert_eq!(noun.category, Category::Agreement);
    assert_eq!(noun.replacements[0], "children");
    for finding in &findings {
        let mut distinct = finding.replacements.clone();
        distinct.sort();
        distinct.dedup();
        assert_eq!(distinct.len(), finding.replacements.len());
        assert!(finding.replacements.len() <= 5);
    }
    // Two rules agree on one edit.
    let findings = analyze(&mut Analyzer::new(Dialect::American), "It is more better.");
    assert_eq!(findings.len(), 1);
    assert_eq!(findings[0].replacements, ["better"]);
}

#[test]
fn only_allowlisted_rules_run() {
    // Style rules of the full Harper set fire on these.
    assert_flagged("It was very unique, and all of the sites agreed.", &[]);
    let listed: Vec<_> = capabilities(Dialect::American)
        .iter()
        .flat_map(|c| c.rules.clone())
        .collect();
    let text = "i dont recieve  it , and she go to a apple. It depends of me.";
    for finding in analyze(&mut Analyzer::new(Dialect::American), text) {
        assert!(listed.contains(&finding.rule.as_str()), "{}", finding.rule);
    }
}

#[test]
fn capabilities_name_the_dialect_and_skip_missing_groups() {
    for dialect in DIALECTS {
        let list = capabilities(dialect);
        assert!(list.iter().all(|c| c.category != Category::SentenceReview));
        let regional = list.last().unwrap();
        assert_eq!(regional.category, Category::RegionalConsistency);
    }
    assert_ne!(capabilities(DIALECTS[0]), capabilities(DIALECTS[1]));
}

#[test]
fn machine_text_is_skipped() {
    for text in [
        "See https://example.org/recieve and mail a.b@example.org today.",
        "Write to teh.adress@example.org please.",
        "Open /home/user/projcts/notes.txt or ~/adress and read reprot.pdf today.",
        "Set max_retrys and call myVarible from getUserNme first.",
        "Run `recieve()` now.",
        "Fenced ```\nteh  code , here\n``` stays.",
        "BRCA1, TP53, Ki-67 and HER2 were measured.",
        "We added 5mg, then 10 mmol/L and 2 \u{b5}L.",
        "The NATO and PCRs data use mRNA at pH 7.",
        "Thank you all \u{1f469}\u{200d}\u{1f52c} \u{1f389} for coming.",
        "She had had enough, and I know that that was true.",
        "The patient had a flat affect.",
    ] {
        assert_flagged(text, &[]);
    }
    assert_flagged("The drug had an adverse affect.", &["affect"]);
    assert_flagged("It is is here.", &["is is"]);
}

#[test]
fn quoted_titles_keep_their_spelling() {
    assert_flagged("He said \"Color Purple\" is a title.", &[]);
    assert_flagged("He said \u{201c}Color Purple\u{201d} is a title.", &[]);
    // A real typo in quotes is still reported.
    assert_flagged("He said \"Recieve it\" to me.", &["Recieve"]);
}

#[test]
fn ranges_stay_on_grapheme_boundaries() {
    // Decomposed text is read as composed and reported in source bytes.
    assert_flagged("The nai\u{308}ve method works.", &[]);
    let text = "A cafe\u{301} recieve\u{301}d the parcel.";
    for dialect in DIALECTS {
        for finding in analyze(&mut Analyzer::new(dialect), text) {
            Document::new(text)
                .snapshot()
                .propose(finding.range, "")
                .expect("grapheme boundaries");
            assert_eq!(finding.expected, "recieve\u{301}d");
        }
    }
    // A mark on a space makes one cluster. Nothing may split it.
    for text in [
        "Wait \u{301}, then go.",
        "It is  \u{301}here \u{200d}, now.",
    ] {
        let document = Document::new(text);
        for finding in analyze(&mut Analyzer::new(Dialect::American), text) {
            document
                .snapshot()
                .propose(finding.range, "")
                .expect("grapheme boundaries");
        }
    }
}

#[test]
fn line_breaks_are_not_errors() {
    for text in [
        "The results of the study\nwere clear and the team\nagreed.",
        "The results of the study\r\nwere clear.\r\n\r\nThe team agreed.\r\n",
    ] {
        assert_flagged(text, &[]);
    }
    assert_flagged("First line.\r\nWe recieve it.\r\n", &["recieve"]);
}

#[test]
fn one_block_is_analyzed_alone() {
    let text = "We recieve it.\n\nShe go home.\n";
    let document = Document::new(text);
    let mut analyzer = Analyzer::new(Dialect::American);
    let second = analyzer.analyze(&document.snapshot(), std::slice::from_ref(&(16..28)));
    assert_eq!(second.len(), 1);
    assert_eq!(second[0].range, 20..22);
}

#[test]
fn text_between_prose_ranges_is_hidden() {
    // A Markdown line with emphasis, a link and code, as a projection gives it.
    let text = "We **recieve** an [apple](http://teh.example/adress), `teh`, then go.";
    let prose: Vec<_> = ["We ", "recieve", " an ", "apple", ", ", ", then go."]
        .iter()
        .scan(0, |from, part| {
            let start = *from + text[*from..].find(part).unwrap();
            *from = start + part.len();
            Some(start..*from)
        })
        .collect();
    let document = Document::new(text);
    for dialect in DIALECTS {
        let findings = Analyzer::new(dialect).analyze(&document.snapshot(), &prose);
        let found: Vec<_> = findings.iter().map(|f| f.expected.as_str()).collect();
        assert_eq!(found, ["recieve"], "{findings:?}");
    }
}

#[test]
fn personal_terms_suppress_spelling_only() {
    let mut analyzer = Analyzer::new(Dialect::American);
    let mut found = |terms: &[&str], text: &str| {
        analyzer.set_personal_terms(terms);
        analyze(&mut analyzer, text)
            .into_iter()
            .map(|f| f.expected)
            .collect::<Vec<_>>()
    };
    let text = "Kitchin works. We like kitchin.";
    assert_eq!(found(&[], text), ["Kitchin", "kitchin"]);
    // A lowercase term covers its sentence-initial form.
    assert!(found(&["kitchin"], text).is_empty());
    // A capitalized term covers only itself.
    assert_eq!(found(&["Kitchin"], text), ["kitchin"]);
    assert_eq!(found(&["kitchin"], "We like Kitchin."), ["Kitchin"]);
    // Both sides are compared in NFC.
    assert!(found(&["kitch\u{e9}n"], "We like kitche\u{301}n.").is_empty());
    // Other rules still apply to a personal term.
    assert_eq!(found(&["go"], "She go home."), ["go"]);
}

#[test]
fn a_dialect_switch_changes_findings_and_retires_old_ones() {
    let text = "The colour and the color.";
    let mut document = Document::new(text);
    let mut analyzer = Analyzer::new(Dialect::American);
    let whole = 0..text.len();
    let old = analyzer.analyze(&document.snapshot(), std::slice::from_ref(&whole));
    assert_eq!(old.len(), 1);
    assert_eq!(old[0].expected, "colour");
    assert_eq!(old[0].category, Category::RegionalConsistency);
    assert_eq!(old[0].replacements[0], "color");

    analyzer.set_dialect(Dialect::British);
    assert!(!analyzer.is_loaded());
    document.advance_generation();
    let new = analyzer.analyze(&document.snapshot(), std::slice::from_ref(&whole));
    assert_eq!(new.len(), 1);
    assert_eq!(new[0].expected, "color");
    assert_eq!(new[0].replacements[0], "colour");

    let snapshot = document.snapshot();
    let open = Protection::new(&snapshot, Vec::new()).unwrap();
    assert_eq!(
        document.apply(&old[0].proposal(0).unwrap(), &open),
        Err(EditError::StaleGeneration)
    );
    document.apply(&new[0].proposal(0).unwrap(), &open).unwrap();
    assert_eq!(document.text(), "The colour and the colour.");
}

/// Pieces that stress offsets, masking and skipping.
const PIECES: &[&str] = &[
    "a",
    "an",
    "go",
    "She",
    "i",
    "recieve",
    "childs",
    "affect",
    "had",
    "cant",
    "BRCA1",
    "5",
    "mg",
    " ",
    "  ",
    "\n",
    "\r\n",
    ".",
    ",",
    "'",
    "\"",
    "\u{201c}",
    "`",
    "```",
    "@",
    "/",
    "_",
    "-",
    "http://",
    "\u{301}",
    "e\u{301}",
    "\u{e9}",
    "\u{200d}",
    "\u{1f469}",
    "\u{1f1e7}",
    "\u{feff}",
    "\u{a0}",
    "\u{2028}",
    "\t",
];

#[test]
fn random_text_never_breaks_the_contract() {
    use proptest::prelude::*;
    use proptest::test_runner::TestRunner;

    let analyzer = std::cell::RefCell::new(Analyzer::new(Dialect::American));
    let pieces = proptest::collection::vec(proptest::sample::select(PIECES), 0..40);
    TestRunner::new(ProptestConfig {
        cases: 512,
        failure_persistence: None,
        ..ProptestConfig::default()
    })
    .run(&(pieces, any::<(u16, u16)>()), |(pieces, cuts)| {
        let text = pieces.concat();
        let document = Document::new(text.as_str());
        let snapshot = document.snapshot();
        // Two prose ranges with a hidden part between them.
        let boundary = |cut: u16| {
            let mut at = usize::from(cut) % (text.len() + 1);
            while !text.is_char_boundary(at) {
                at -= 1;
            }
            at
        };
        let (mut from, mut to) = (boundary(cuts.0), boundary(cuts.1));
        if from > to {
            std::mem::swap(&mut from, &mut to);
        }
        let prose = [0..from, to..text.len()];
        for finding in analyzer.borrow_mut().analyze(&snapshot, &prose) {
            // Touching ranges are one run of prose.
            prop_assert!(from == to || finding.range.end <= from || finding.range.start >= to);
            prop_assert_eq!(&text[finding.range.clone()], &finding.expected);
            prop_assert!(snapshot.propose(finding.range.clone(), "").is_ok());
        }
        Ok(())
    })
    .unwrap();
}

#[test]
fn an_analyzer_runs_on_a_worker_thread() {
    let (jobs, inbox) = std::sync::mpsc::channel::<nativefy_core::Snapshot>();
    let (outbox, results) = std::sync::mpsc::channel();
    let worker = std::thread::spawn(move || {
        let mut analyzer = Analyzer::new(Dialect::American);
        for snapshot in inbox {
            let whole = 0..snapshot.text().len();
            let findings = analyzer.analyze(&snapshot, std::slice::from_ref(&whole));
            outbox.send(findings).unwrap();
        }
    });
    jobs.send(Document::new("We recieve it.").snapshot())
        .unwrap();
    assert_eq!(results.recv().unwrap().len(), 1);
    drop(jobs);
    worker.join().unwrap();
}

/// Each line was a false alarm on published prose, or has the same shape.
#[test]
fn published_prose_raises_no_false_alarm() {
    for text in [
        "The analyses of C. elegans were done in vivo and in vitro.",
        "We kept Salmonella spp. isolates and Smith et al. agreed.",
        "Treatment had large effects on growth. The rule is in effect now.",
        "They used random effects models to affect the outcome.",
        "We show that (i) the dose matters and (ii) the time matters.",
        "In bacteria, polymerase I is thought to be central.",
        "He appeared at a hearing after a shooting near the school.",
        "An SUV hit a Ugandan truck.",
        "The seroprevalence and the multimorbidity rose.",
        "Yesterday Parubiy met Araghchi in Caloundra.",
    ] {
        assert_flagged(text, &[]);
    }
}

#[test]
fn filtered_rules_still_find_real_errors() {
    assert_flagged("It is a increasingly common problem.", &["a"]);
    assert_flagged("We compared two softwares.", &["softwares"]);
    assert_flagged("we saw it. they left.", &["we", "they"]);
    assert_flagged("The Austrailian team won.", &["Austrailian"]);
    assert_flagged(
        "The goverment recieved teh letter.",
        &["goverment", "recieved", "teh"],
    );
}

#[test]
fn a_capital_article_keeps_its_shape() {
    let findings = analyze(
        &mut Analyzer::new(Dialect::American),
        "A MRI scan was done.",
    );
    assert_eq!(findings[0].replacements, ["An"]);
}

/// Known cost of the filters. See docs/PROSE_REPORT.md.
#[test]
fn a_word_far_from_any_known_word_is_not_reported() {
    assert_flagged("We like zorblat.", &[]);
    assert_flagged(
        "The presense of the drug may effect sleep.",
        &["presense", "effect"],
    );
}
