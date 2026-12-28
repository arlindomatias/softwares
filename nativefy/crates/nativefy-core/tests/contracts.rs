use std::ops::Range;

use nativefy_core::{
    Category, Confidence, Document, EditError, Finding, Proposal, Protection, Snapshot,
};

fn open(snapshot: &Snapshot) -> Protection {
    Protection::new(snapshot, Vec::new()).unwrap()
}

fn protect(document: &Document, range: Range<usize>) -> Protection {
    Protection::new(&document.snapshot(), vec![range]).unwrap()
}

fn proposal(document: &Document, range: Range<usize>, replacement: &str) -> Proposal {
    document.snapshot().propose(range, replacement).unwrap()
}

fn finding(document: &Document, range: Range<usize>) -> Finding {
    Finding {
        document: document.id(),
        revision: document.revision(),
        generation: document.generation(),
        rule: "rule".into(),
        rule_version: "1".into(),
        category: Category::Mechanics,
        confidence: Confidence::High,
        explanation: "why".into(),
        expected: document.text()[range.clone()].into(),
        range,
        replacements: vec!["first".into(), "second".into()],
        manual_only: false,
    }
}

fn refused(document: &mut Document, proposal: &Proposal, protection: &Protection) -> EditError {
    let (text, revision) = (document.text().to_owned(), document.revision());
    let error = document.apply(proposal, protection).unwrap_err();
    assert_eq!(document.text(), text);
    assert_eq!(document.revision(), revision);
    error
}

#[test]
fn applies_a_current_proposal() {
    let mut document = Document::new("teh cat");
    let finding = finding(&document, 0..3);
    let protection = open(&document.snapshot());
    let done = document
        .apply(&finding.proposal(1).unwrap(), &protection)
        .unwrap();
    assert_eq!(document.text(), "second cat");
    assert!(done.after() > done.before());
    assert!(finding.proposal(2).is_none());
}

#[test]
fn refuses_stale_or_foreign_proposals() {
    let mut document = Document::new("teh cat");
    let old = proposal(&document, 0..3, "the");

    let mut other = Document::new("teh cat");
    let protection = open(&other.snapshot());
    assert_eq!(
        refused(&mut other, &old, &protection),
        EditError::WrongDocument
    );

    document.edit(7..7, "s").unwrap();
    let protection = open(&document.snapshot());
    assert_eq!(
        refused(&mut document, &old, &protection),
        EditError::StaleRevision
    );
    // Same bytes again, still a new revision.
    document.undo().unwrap();
    let protection = open(&document.snapshot());
    assert_eq!(
        refused(&mut document, &old, &protection),
        EditError::StaleRevision
    );

    let current = proposal(&document, 0..3, "the");
    document.advance_generation();
    let protection = open(&document.snapshot());
    assert_eq!(
        refused(&mut document, &current, &protection),
        EditError::StaleGeneration
    );
}

#[test]
fn refuses_protection_of_another_revision_or_document() {
    let mut document = Document::new("teh cat");
    let early = open(&document.snapshot());
    document.edit(7..7, "s").unwrap();
    let current = proposal(&document, 0..3, "the");
    assert_eq!(
        refused(&mut document, &current, &early),
        EditError::StaleProtection
    );
    let mut other = Document::new("");
    other.edit(0..0, "teh cats").unwrap();
    let foreign = open(&other.snapshot());
    assert_eq!(
        refused(&mut document, &current, &foreign),
        EditError::StaleProtection
    );
}

#[test]
fn refuses_bad_ranges() {
    // 0 'e' 1 accent 3 CR 4 LF 5
    let mut document = Document::new("e\u{301}\r\n");
    let snapshot = document.snapshot();
    let protection = open(&snapshot);
    let mut bad = proposal(&document, 0..3, "x");
    for (range, error) in [
        (0..6, EditError::OutOfBounds),
        (Range { start: 3, end: 0 }, EditError::OutOfBounds),
        (0..2, EditError::SplitsScalar),
        (0..1, EditError::SplitsGrapheme),
        (4..5, EditError::SplitsGrapheme),
    ] {
        assert_eq!(snapshot.propose(range.clone(), "x"), Err(error));
        bad.range = range;
        assert_eq!(refused(&mut document, &bad, &protection), error);
    }
    assert_eq!(document.edit(0..6, ""), Err(EditError::OutOfBounds));
    assert_eq!(document.edit(0..2, ""), Err(EditError::SplitsScalar));
    assert_eq!(
        Protection::new(&snapshot, std::iter::once(0..2).collect()).err(),
        Some(EditError::SplitsScalar)
    );
    // Typing may split a cluster, as Backspace does.
    document.edit(1..3, "").unwrap();
    assert_eq!(document.text(), "e\r\n");
}

#[test]
fn refuses_changed_text() {
    let mut document = Document::new("teh cat");
    let protection = open(&document.snapshot());
    let mut wrong = proposal(&document, 0..3, "the");
    wrong.expected = "tea".into();
    assert_eq!(
        refused(&mut document, &wrong, &protection),
        EditError::TextMismatch
    );
}

#[test]
fn protection_boundaries() {
    // Protected: bytes 2..5.
    let text = "a `x` b";
    for (range, allowed) in [
        (0..2, true),
        (5..7, true),
        (0..3, false),
        (4..6, false),
        (3..4, false),
        (0..7, false),
        (1..1, true),
        (2..2, false),
        (3..3, false),
        (5..5, false),
        (6..6, true),
    ] {
        let mut document = Document::new(text);
        let edit = proposal(&document, range.clone(), "new");
        let protection = protect(&document, 2..5);
        let result = document.apply(&edit, &protection).map(|_| ());
        let expected = if allowed {
            Ok(())
        } else {
            Err(EditError::Protected)
        };
        assert_eq!(result, expected, "{range:?}");
    }
    let mut document = Document::new(text);
    let edit = proposal(&document, 0..7, "new");
    let protection = protect(&document, 3..3);
    document.apply(&edit, &protection).unwrap();
    // Typing is not restricted.
    let mut document = Document::new(text);
    document.edit(3..4, "y").unwrap();
}

#[test]
fn batches_are_atomic_and_one_undo_step() {
    let mut document = Document::new("aa bb cc");
    let protection = protect(&document, 6..8);
    let a = proposal(&document, 0..2, "A");
    let b = proposal(&document, 3..5, "BBB");
    for (bad, error) in [
        (proposal(&document, 1..4, ""), EditError::Overlap),
        (a.clone(), EditError::Overlap),
        (proposal(&document, 3..3, "x"), EditError::Overlap),
        (proposal(&document, 6..8, "C"), EditError::Protected),
    ] {
        let batch = [b.clone(), a.clone(), bad];
        assert_eq!(document.apply_all(&batch, &protection), Err(error));
        assert_eq!(document.text(), "aa bb cc");
    }
    // An insertion where a replacement ends has a defined order.
    let c = proposal(&document, 5..5, "!");
    document.apply_all(&[c, b, a], &protection).unwrap();
    assert_eq!(document.text(), "A BBB! cc");
    document.undo().unwrap();
    assert_eq!(document.text(), "aa bb cc");
    assert!(document.undo().is_none());
    document.redo().unwrap();
    assert_eq!(document.text(), "A BBB! cc");
    assert!(document.redo().is_none());
}

#[test]
fn history_restores_bytes_and_new_edits_drop_redo() {
    let original = "\u{FEFF}a\r\nb\rc\n\rd\ne";
    let mut document = Document::new(original);
    document.replace_text("\u{FEFF}a\n\r\nb\rc\n\rd\ne");
    document.edit(0..3, "").unwrap();
    let changed = document.text().to_owned();
    document.undo().unwrap();
    document.undo().unwrap();
    assert_eq!(document.text().as_bytes(), original.as_bytes());
    document.redo().unwrap();
    document.redo().unwrap();
    assert_eq!(document.text(), changed);
    document.undo().unwrap();
    document.edit(0..0, "z").unwrap();
    assert!(document.redo().is_none());
}

#[test]
fn an_edit_without_effect_keeps_revision_and_redo() {
    let mut document = Document::new("a");
    document.edit(1..1, "b").unwrap();
    document.undo().unwrap();
    let revision = document.revision();
    let done = document.replace_text("a");
    assert!(done.changes().is_empty());
    assert_eq!(document.revision(), revision);
    assert!(document.redo().is_some());
}

#[test]
fn replace_text_records_the_changed_span_only() {
    let mut document = Document::new("né nè");
    let done = document.replace_text("nè nè");
    assert_eq!(done.changes()[0].range, 1..3);
    assert_eq!(done.changes()[0].inserted, "è");
}

#[test]
fn rebase_shifts_or_invalidates() {
    let mut document = Document::new("one two three");
    for (range, replacement, expected) in [
        (0..3, "1", Some(2..5)),
        (13..13, "!", Some(4..7)),
        (3..4, "", None),
        (4..4, "x", None),
        (7..7, "s", None),
        (5..6, "o", None),
        (0..13, "", None),
    ] {
        let two = finding(&document, 4..7);
        let done = document.edit(range.clone(), replacement).unwrap();
        assert_eq!(done.rebase(&two), expected, "{range:?}");
        let back = document.undo().unwrap();
        // The old finding is now two revisions behind.
        assert_eq!(back.rebase(&two), None);
    }
    let current = finding(&document, 4..7);
    let done = Document::new("one two three").edit(0..0, "x").unwrap();
    assert_eq!(done.rebase(&current), None);
}

#[test]
fn messages_hold_no_text() {
    let mut document = Document::new("secret");
    let protection = open(&document.snapshot());
    let mut wrong = proposal(&document, 0..6, "x");
    wrong.expected = "other".into();
    let error = refused(&mut document, &wrong, &protection);
    assert!(!error.to_string().contains("secret"));
    assert!(!format!("{error:?}").contains("secret"));
}

fn typed(document: &mut Document, text: &str) {
    for c in text.chars() {
        let new = format!("{}{c}", document.text());
        document.type_text(&new);
    }
}

fn history(document: &mut Document) -> Vec<String> {
    let mut texts = Vec::new();
    while document.undo().is_some() {
        texts.push(document.text().to_owned());
    }
    texts
}

#[test]
fn typing_is_undone_by_word() {
    let mut document = Document::new("");
    typed(&mut document, "one two  three");
    assert_eq!(history(&mut document), ["one two  ", "one ", ""]);
    while document.redo().is_some() {}
    assert_eq!(document.text(), "one two  three");
}

#[test]
fn a_break_ends_the_typing_group() {
    let mut document = Document::new("");
    typed(&mut document, "ab");
    document.break_undo_group();
    typed(&mut document, "cd");
    assert_eq!(history(&mut document), ["ab", ""]);
}

#[test]
fn other_edits_end_the_typing_group() {
    let mut document = Document::new("");
    typed(&mut document, "ab");
    document.replace_text("ab\n");
    typed(&mut document, "c");
    document.replace_text("ab\n");
    typed(&mut document, "d");
    assert_eq!(history(&mut document), ["ab\n", "ab\nc", "ab\n", "ab", ""]);
}

#[test]
fn undo_and_redo_end_the_typing_group() {
    let mut document = Document::new("");
    typed(&mut document, "ab");
    document.undo();
    document.redo();
    typed(&mut document, "c");
    assert_eq!(history(&mut document), ["ab", ""]);
}

#[test]
fn only_adjacent_insertions_join() {
    let mut document = Document::new("xy");
    document.type_text("axy");
    document.type_text("axyb");
    assert_eq!(history(&mut document), ["axy", "xy"]);
}

#[test]
fn typing_over_a_selection_starts_a_group() {
    let mut document = Document::new("");
    typed(&mut document, "old");
    document.type_text("n");
    typed(&mut document, "ew");
    assert_eq!(history(&mut document), ["old", ""]);
}
