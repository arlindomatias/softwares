//! T02 and T03: offsets and conflicts over random Unicode text.

use std::ops::Range;

use nativefy_core::{
    Category, Confidence, Document, EditError, Finding, OffsetIndex, Proposal, Protection,
};
use proptest::collection::vec;
use proptest::prelude::*;
use proptest::sample::select;
use unicode_segmentation::UnicodeSegmentation;

const PIECES: &[&str] = &[
    "a",
    "b",
    " ",
    "`",
    "é",
    "e\u{301}",
    "\u{301}",
    "👨\u{200D}👩\u{200D}👧",
    "👨",
    "\u{200D}",
    "🇧🇷",
    "🇦",
    "世",
    "\u{FEFF}",
    "\r\n",
    "\n",
    "\r",
    "\n\r",
];

fn text(pieces: usize) -> impl Strategy<Value = String> {
    vec(select(PIECES), 0..pieces).prop_map(|pieces| pieces.concat())
}

/// Two seeds for a range and a replacement.
type Seed = (usize, usize, String);

fn seeds(count: usize) -> impl Strategy<Value = Vec<Seed>> {
    vec((any::<usize>(), any::<usize>(), text(4)), 0..count)
}

fn scalar_boundaries(text: &str) -> Vec<usize> {
    let mut all: Vec<usize> = text.char_indices().map(|(byte, _)| byte).collect();
    all.push(text.len());
    all
}

fn grapheme_boundaries(text: &str) -> Vec<usize> {
    let mut all: Vec<usize> = text.grapheme_indices(true).map(|(byte, _)| byte).collect();
    all.push(text.len());
    all
}

/// A range between two of the boundaries, at most `span` boundaries long.
fn pick(boundaries: &[usize], a: usize, b: usize, span: usize) -> Range<usize> {
    let start = a % boundaries.len();
    let end = (start + b % span).min(boundaries.len() - 1);
    boundaries[start]..boundaries[end]
}

fn proposals(document: &Document, seeds: &[Seed]) -> Vec<Proposal> {
    let snapshot = document.snapshot();
    let boundaries = grapheme_boundaries(snapshot.text());
    seeds
        .iter()
        .map(|(a, b, new)| {
            snapshot
                .propose(pick(&boundaries, *a, *b, 4), new.clone())
                .unwrap()
        })
        .collect()
}

fn overlap(proposals: &[Proposal]) -> bool {
    proposals.iter().enumerate().any(|(i, a)| {
        proposals[i + 1..].iter().any(|b| {
            let shared = a.range.start < b.range.end && b.range.start < a.range.end;
            shared || a.range.start == b.range.start
        })
    })
}

fn forbidden(edit: &Range<usize>, kept: &[Range<usize>]) -> bool {
    kept.iter().filter(|kept| !kept.is_empty()).any(|kept| {
        if edit.is_empty() {
            kept.start <= edit.start && edit.start <= kept.end
        } else {
            edit.clone().any(|byte| kept.contains(&byte))
        }
    })
}

/// Reference: splice from the back, so earlier offsets stay valid.
fn splice(text: &str, proposals: &[Proposal]) -> String {
    let mut sorted = proposals.to_vec();
    sorted.sort_by_key(|p| (p.range.start, p.range.end));
    let mut result = text.to_owned();
    for p in sorted.iter().rev() {
        result.replace_range(p.range.clone(), &p.replacement);
    }
    result
}

fn finding(document: &Document, range: Range<usize>) -> Finding {
    Finding {
        document: document.id(),
        revision: document.revision(),
        generation: document.generation(),
        rule: String::new(),
        rule_version: String::new(),
        category: Category::Mechanics,
        confidence: Confidence::High,
        explanation: String::new(),
        expected: document.text()[range.clone()].into(),
        range,
        replacements: Vec::new(),
        manual_only: false,
    }
}

#[derive(Clone, Debug)]
enum Step {
    Type(usize, usize, String),
    Replace(String),
    Batch(Vec<Seed>),
    Undo,
    Redo,
}

fn step() -> impl Strategy<Value = Step> {
    prop_oneof![
        3 => (any::<usize>(), any::<usize>(), text(5)).prop_map(|(a, b, t)| Step::Type(a, b, t)),
        1 => text(20).prop_map(Step::Replace),
        2 => seeds(5).prop_map(Step::Batch),
        1 => Just(Step::Undo),
        1 => Just(Step::Redo),
    ]
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(1000))]

    #[test]
    fn offsets_round_trip(text in text(300)) {
        let index = OffsetIndex::new(&text);
        let boundaries = scalar_boundaries(&text);
        for (scalar, &byte) in boundaries.iter().enumerate() {
            prop_assert_eq!(index.byte(scalar), Some(byte));
            prop_assert_eq!(index.scalar(byte), Some(scalar));
        }
        prop_assert_eq!(index.byte(boundaries.len()), None);
        for byte in 0..=text.len() + 1 {
            prop_assert_eq!(index.scalar(byte).is_some(), boundaries.contains(&byte));
        }
    }

    #[test]
    fn only_grapheme_ranges_are_proposed(text in text(30), a in any::<usize>(), b in any::<usize>()) {
        let snapshot = Document::new(text.clone()).snapshot();
        let range = pick(&scalar_boundaries(&text), a, b, 8);
        let graphemes = grapheme_boundaries(&text);
        let whole = graphemes.contains(&range.start) && graphemes.contains(&range.end);
        prop_assert_eq!(snapshot.propose(range, "x").is_ok(), whole);
    }

    #[test]
    fn stale_proposals_change_nothing(
        start in text(30),
        seed in vec((any::<usize>(), any::<usize>(), text(4)), 1..3),
        later in (any::<usize>(), select(PIECES)),
        kind in 0..4,
    ) {
        let document = Document::new(start.clone());
        let old = proposals(&document, &seed);
        let mut target = match kind {
            // Same text, another document.
            0 => Document::new(start.clone()),
            _ => document,
        };
        let expected = match kind {
            0 => EditError::WrongDocument,
            1 => {
                target.advance_generation();
                EditError::StaleGeneration
            }
            _ => {
                let boundaries = scalar_boundaries(&start);
                let at = boundaries[later.0 % boundaries.len()];
                target.edit(at..at, later.1).unwrap();
                if kind == 3 {
                    target.undo().unwrap();
                }
                EditError::StaleRevision
            }
        };
        let text = target.text().to_owned();
        let revision = target.revision();
        let protection = Protection::new(&target.snapshot(), Vec::new()).unwrap();
        prop_assert_eq!(target.apply_all(&old, &protection), Err(expected));
        prop_assert_eq!(target.apply(&old[0], &protection), Err(expected));
        prop_assert_eq!(target.text(), text);
        prop_assert_eq!(target.revision(), revision);
    }

    #[test]
    fn batches_and_protection(
        start in text(30),
        seed in seeds(5),
        kept in vec((any::<usize>(), any::<usize>()), 0..3),
    ) {
        let mut document = Document::new(start.clone());
        let batch = proposals(&document, &seed);
        let boundaries = scalar_boundaries(&start);
        let kept: Vec<_> = kept.iter().map(|&(a, b)| pick(&boundaries, a, b, 5)).collect();
        let protection = Protection::new(&document.snapshot(), kept.clone()).unwrap();
        let protected = batch.iter().any(|p| forbidden(&p.range, &kept));
        let result = document.apply_all(&batch, &protection);
        if protected {
            prop_assert_eq!(result, Err(EditError::Protected));
            prop_assert_eq!(document.text(), &start);
        } else if overlap(&batch) {
            prop_assert_eq!(result, Err(EditError::Overlap));
            prop_assert_eq!(document.text(), &start);
        } else {
            prop_assert!(result.is_ok());
            prop_assert_eq!(document.text(), splice(&start, &batch));
            for kept in kept.iter().filter(|kept| !kept.is_empty()) {
                let before = batch.iter().filter(|p| p.range.end <= kept.start && p.range.start < kept.end);
                let at = before.fold(kept.start, |at, p| at + p.replacement.len() - p.range.len());
                prop_assert_eq!(
                    document.text().get(at..at + kept.len()),
                    Some(&start[kept.clone()])
                );
            }
            document.undo();
            prop_assert_eq!(document.text(), &start);
        }
    }

    #[test]
    fn undo_restores_every_state(start in text(30), steps in vec(step(), 0..30)) {
        let mut document = Document::new(start.clone());
        // Reference: one full copy of the text per undo step.
        let mut past: Vec<String> = Vec::new();
        let mut future: Vec<String> = Vec::new();
        for step in steps {
            let before = document.text().to_owned();
            let revision = document.revision();
            match step {
                Step::Type(a, b, new) => {
                    let range = pick(&scalar_boundaries(&before), a, b, 6);
                    let mut expected = before.clone();
                    expected.replace_range(range.clone(), &new);
                    document.edit(range, new).unwrap();
                    prop_assert_eq!(document.revision() == revision, expected == before);
                    prop_assert_eq!(document.text(), expected);
                }
                Step::Replace(new) => {
                    document.replace_text(&new);
                    prop_assert_eq!(document.text(), new);
                }
                Step::Batch(seed) => {
                    let batch = proposals(&document, &seed);
                    let protection = Protection::new(&document.snapshot(), Vec::new()).unwrap();
                    if document.apply_all(&batch, &protection).is_ok() {
                        prop_assert_eq!(document.text(), splice(&before, &batch));
                    }
                }
                Step::Undo => {
                    prop_assert_eq!(document.undo().is_some(), !past.is_empty());
                    if let Some(text) = past.pop() {
                        prop_assert_eq!(document.text(), text);
                        future.push(before);
                        prop_assert!(document.revision() > revision);
                    }
                    continue;
                }
                Step::Redo => {
                    prop_assert_eq!(document.redo().is_some(), !future.is_empty());
                    if let Some(text) = future.pop() {
                        prop_assert_eq!(document.text(), text);
                        past.push(before);
                        prop_assert!(document.revision() > revision);
                    }
                    continue;
                }
            }
            // A batch may move text around and leave it equal. That is still a step.
            if document.revision() == revision {
                prop_assert_eq!(document.text(), before);
            } else {
                prop_assert!(document.revision() > revision);
                past.push(before);
                future.clear();
            }
        }
        while document.redo().is_some() {}
        let last = document.text().to_owned();
        while document.undo().is_some() {}
        prop_assert_eq!(document.text().as_bytes(), start.as_bytes());
        while document.redo().is_some() {}
        prop_assert_eq!(document.text().as_bytes(), last.as_bytes());
    }

    #[test]
    fn rebased_ranges_keep_their_text(
        start in text(30),
        seed in seeds(4),
        spot in (any::<usize>(), any::<usize>()),
        replace in proptest::option::of(text(30)),
    ) {
        let mut document = Document::new(start.clone());
        let range = pick(&grapheme_boundaries(&start), spot.0, spot.1, 5);
        let finding = finding(&document, range.clone());
        let done = match replace {
            Some(new) => document.replace_text(&new),
            None => {
                let batch = proposals(&document, &seed);
                prop_assume!(!overlap(&batch));
                let protection = Protection::new(&document.snapshot(), Vec::new()).unwrap();
                document.apply_all(&batch, &protection).unwrap()
            }
        };
        let touched = done
            .changes()
            .iter()
            .any(|c| c.range.start <= range.end && range.start <= c.range.end);
        match done.rebase(&finding) {
            None => prop_assert!(touched),
            Some(new) => {
                prop_assert!(!touched);
                prop_assert_eq!(&document.text()[new.clone()], &start[range.clone()]);
                // The neighbors are unchanged too.
                prop_assert_eq!(
                    document.text()[..new.start].chars().next_back(),
                    start[..range.start].chars().next_back()
                );
                prop_assert_eq!(
                    document.text()[new.end..].chars().next(),
                    start[range.end..].chars().next()
                );
            }
        }
    }

    #[test]
    fn grouped_typing_steps_through_earlier_states(
        start in text(12),
        keys in vec((any::<usize>(), select(PIECES), 0..4usize), 0..40),
    ) {
        let mut document = Document::new(start.clone());
        let mut states = vec![start.clone()];
        let mut caret = 0;
        for (at, piece, kind) in keys {
            let before = document.text().to_owned();
            let boundaries = scalar_boundaries(&before);
            // Mostly type on at the caret, sometimes move or break.
            if kind == 0 {
                caret = boundaries[at % boundaries.len()];
                document.break_undo_group();
            }
            while !before.is_char_boundary(caret.min(before.len())) {
                caret -= 1;
            }
            caret = caret.min(before.len());
            let mut new = before.clone();
            new.insert_str(caret, piece);
            document.type_text(&new);
            caret += piece.len();
            prop_assert_eq!(document.text(), &new);
            states.push(new);
        }
        let last = document.text().to_owned();
        let mut at = states.len();
        while document.undo().is_some() {
            let found = states[..at].iter().rposition(|state| state == document.text());
            prop_assert!(found.is_some(), "undo made a text that never existed");
            at = found.unwrap_or(0);
        }
        prop_assert_eq!(document.text(), &start);
        while document.redo().is_some() {}
        prop_assert_eq!(document.text(), &last);
    }
}
