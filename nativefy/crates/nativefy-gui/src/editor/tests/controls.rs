//! NAT-014: rigor, rule switches, substitutions, Fix all and autocorrect.

use iced::keyboard::key::{Code, Named};

use super::review::{Window, checked, ctrl, ctrl_shift, escape, f, f8, found, report, select};
use super::*;

/// An app with these substitutions.
fn with(pairs: &[(&str, &str)]) -> App {
    let mut app = App::new();
    for (from, to) in pairs {
        add(&mut app, from, to);
    }
    app
}

fn add(app: &mut App, from: &str, to: &str) {
    app.send(Message::DraftFrom(from.to_string()));
    app.send(Message::DraftTo(to.to_string()));
    app.send(Message::AddSubstitution);
}

fn typing(pairs: &[(&str, &str)]) -> App {
    let mut app = with(pairs);
    app.send(Message::ToggleSettings);
    app.send(Message::ToggleAutocorrect);
    assert!(app.editor.settings.autocorrect);
    app
}

fn previewing(app: &App) -> bool {
    app.editor.session.previewing()
}

#[test]
fn fix_all_previews_applies_the_safe_ones_and_one_undo_restores() {
    let source = "We saw the the cell  and a apple , but recieve it.\r\n\r\nThe the end\r\n";
    let mut app = App::new();
    let path = app.file("a.txt", source);
    app.open(&path);
    let mut checked = checked(app);
    let app = &mut checked.app;
    app.act(Action::Move(Motion::DocumentEnd));
    app.send(Message::FixAll);
    assert!(previewing(app) && app.text() == source, "only a preview");
    app.send(Message::Cancel);
    assert!(!previewing(app));
    app.send(Message::FixAll);
    app.send(Message::FixAll);
    let fixed = "We saw the cell and an apple, but recieve it.\r\n\r\nThe end\r\n";
    assert_eq!(app.text(), fixed);
    assert_eq!(
        notice(app),
        "Fixed 5 issues. One undo (Ctrl+Z) restores the text."
    );
    assert_eq!(caret(&app.editor.session.content), fixed.len());
    app.send(Message::Undo);
    assert_eq!(app.text(), source);
    assert_eq!(caret(&app.editor.session.content), source.len());
    app.send(Message::Redo);
    assert_eq!(app.text(), fixed);
    app.send(Message::Save);
    assert_eq!(read(&path), fixed);
}

#[test]
fn a_preview_ends_with_any_change() {
    let mut checked = checked(with(&[("teh", "the")]));
    checked.app.paste("See teh cell");
    checked.settle();
    let changes: [fn(&mut App); 6] = [
        |app| app.type_in("!"),
        |app| app.send(Message::Rigor(Rigor::Strict)),
        |app| app.send(Message::Dialect(Dialect::EnGb)),
        |app| app.send(Message::TogglePause),
        |app| app.send(Message::ToggleQuick),
        |app| {
            // Revoking the entry also revokes its fix.
            app.send(Message::List(List::Substitutions));
            app.send(Message::RemoveTerm(Some(0)));
        },
    ];
    for (i, change) in changes.into_iter().enumerate() {
        checked.app.send(Message::FixAll);
        assert!(previewing(&checked.app), "{i}");
        change(&mut checked.app);
        assert!(!previewing(&checked.app), "{i}");
        let before = checked.app.text().to_owned();
        checked.app.send(Message::FixAll);
        assert_eq!(checked.app.text(), before, "{i}");
        // Back to a checked text with a fix.
        if i == 3 {
            checked.app.send(Message::TogglePause);
        }
        if i == 4 {
            checked.app.send(Message::ToggleQuick);
        }
        checked.settle();
        checked.app.send(Message::Cancel);
    }
    assert!(checked.app.editor.session.analysis.safe().is_empty());
}

#[test]
fn conflicting_fixes_are_left_to_the_user() {
    let mut checked = checked(with(&[
        ("in vitro", "in glass"),
        ("vitro", "vial"),
        ("teh", "the"),
    ]));
    checked.app.paste("Grown in vitro by teh team");
    checked.settle();
    assert_eq!(checked.found(), ["in vitro", "vitro", "teh"]);
    checked.app.send(Message::FixAll);
    checked.app.send(Message::FixAll);
    assert_eq!(checked.app.text(), "Grown in vitro by the team");
}

#[test]
fn protected_markdown_survives_fix_all_and_autocorrect() {
    let source =
        "See teh cell, `teh` and [teh](http://a.org/teh).\n\n```\nteh\n```\n\n<kbd>teh</kbd> x\n";
    let mut app = typing(&[("teh", "the")]);
    let path = app.file("a.md", source);
    app.open(&path);
    let mut checked = checked(app);
    checked.app.send(Message::FixAll);
    checked.app.send(Message::FixAll);
    let fixed =
        "See the cell, `teh` and [the](http://a.org/teh).\n\n```\nteh\n```\n\n<kbd>teh</kbd> x\n";
    assert_eq!(checked.app.text(), fixed);

    // Typing a blank after a word inside a fence.
    let app = &mut checked.app;
    app.act(Action::Move(Motion::DocumentStart));
    for _ in 0..3 {
        app.act(Action::Move(Motion::Down));
    }
    app.act(Action::Move(Motion::End));
    app.type_in(" ");
    assert!(app.text().contains("```\nteh \n```"), "{}", app.text());

    // Markup in a substitution would change the structure.
    let mut app = with(&[("teh", "*the*")]);
    let path = app.file("b.md", "See teh cell.\n");
    app.open(&path);
    let mut checked = super::review::checked(app);
    checked.app.send(Message::FixAll);
    checked.app.send(Message::FixAll);
    assert_eq!(checked.app.text(), "See teh cell.\n");
    assert!(notice(&checked.app).contains("Markdown structure"));
}

#[test]
fn autocorrect_starts_off_and_acts_on_finished_words() {
    let mut app = with(&[("teh", "the")]);
    app.type_in("teh ");
    assert_eq!(app.text(), "teh ");

    let mut app = typing(&[("teh", "the"), ("ptc", "patient care"), ("very", "")]);
    app.type_in("teh");
    assert_eq!(app.text(), "teh", "not finished");
    app.type_in(" xteh Teh ptc, x");
    assert_eq!(app.text(), "the xteh Teh patient care, x");
    assert_eq!(caret(&app.editor.session.content), app.text().len());
    app.act(Action::Edit(Edit::Enter));
    app.type_in("(teh)");
    app.act(Action::Edit(Edit::Enter));
    assert_eq!(app.text(), "the xteh Teh patient care, x\n(the)\n");
    // Pasted text is not typed.
    app.paste("teh ");
    assert!(app.text().ends_with("\nteh "));
}

#[test]
fn undo_keeps_the_word_as_typed() {
    let mut app = typing(&[("teh", "the")]);
    app.type_in("See teh ");
    assert_eq!(app.text(), "See the ");
    app.send(Message::Undo);
    assert_eq!(app.text(), "See teh ");
    // The same blank again does not bring it back.
    app.act(Action::Move(Motion::DocumentEnd));
    app.act(Action::Edit(Edit::Backspace));
    app.type_in(" cell teh ");
    assert_eq!(app.text(), "See teh cell the ");
    // An edited word is a new word.
    app.act(Action::Move(Motion::DocumentStart));
    for _ in 0..7 {
        app.act(Action::Move(Motion::Right));
    }
    app.act(Action::Edit(Edit::Backspace));
    app.type_in("h ");
    assert!(app.text().starts_with("See the "), "{}", app.text());
}

#[test]
fn crlf_text_is_autocorrected_in_place() {
    let mut app = typing(&[("teh", "the")]);
    let path = app.file("a.txt", "One\r\n\r\nTwo\r\n");
    app.open(&path);
    app.act(Action::Move(Motion::DocumentEnd));
    app.type_in("teh");
    app.act(Action::Edit(Edit::Enter));
    app.type_in("x");
    assert_eq!(app.text(), "One\r\n\r\nTwo\r\nthe\r\nx");
}

#[test]
fn ignoring_all_covers_the_document_only() {
    let entries: [(&str, &str, &[&str]); 3] = [
        ("teh", "SpellCheck", &["the"]),
        ("wrod", "SpellCheck", &["word"]),
        ("teh", "SpellCheck", &["the"]),
    ];
    let mut app = App::new();
    app.paste("teh wrod teh");
    report(&mut app, &entries);
    select(&mut app, 0);
    app.send(Message::IgnoreAll);
    assert_eq!(found(&app), ["wrod"]);
    let status = "1 possible issue found. 2 ignored.";
    assert_eq!(app.editor.session.analysis.status(), status);
    app.paste(" ");
    report(&mut app, &entries);
    assert_eq!(found(&app), ["wrod"]);
    assert_eq!(app.editor.session.analysis.status(), status);
    app.send(Message::New);
    app.send(Message::Discard);
    app.paste("teh wrod teh");
    report(&mut app, &entries);
    assert_eq!(found(&app), ["teh", "wrod", "teh"]);
}

#[test]
fn a_rule_stays_off_until_the_user_turns_it_on() {
    let mut checked = checked(App::new());
    checked.app.paste("We recieve the the cell");
    checked.settle();
    select(&mut checked.app, 0);
    checked.app.send(Message::TurnOffRule);
    checked.settle();
    assert_eq!(checked.found(), ["the the"]);

    // Also in the next start.
    let (editor, task) = Editor::boot(Ok(dirs(&checked.app.folder)));
    checked.app.editor = editor;
    checked.app.run(task);
    let mut checked = super::review::checked(checked.app);
    checked.app.paste("We recieve the the cell");
    checked.settle();
    assert_eq!(checked.found(), ["the the"]);
    let spelling = nativefy_engine::rules()
        .iter()
        .position(|rule| rule.name == "SpellCheck");
    checked.app.send(Message::List(List::Rules));
    checked.app.send(Message::RemoveTerm(spelling));
    checked.settle();
    assert_eq!(checked.found(), ["recieve", "the the"]);
}

#[test]
fn rigor_and_substitutions_persist_and_bad_ones_are_refused() {
    let mut app = with(&[("teh", "teh2"), ("teh", "the"), ("very", "")]);
    app.send(Message::Rigor(Rigor::Conservative));
    for (from, to) in [("", "x"), ("TB", "the TB")] {
        add(&mut app, from, to);
        assert!(notice(&app).starts_with("Not added."), "{from}");
    }
    let expected = [("teh".into(), "the".into()), ("very".into(), String::new())];
    assert_eq!(app.editor.settings.substitutions, expected);
    let (editor, _) = Editor::boot(Ok(dirs(&app.folder)));
    assert_eq!(editor.settings.substitutions, expected);
    assert_eq!(editor.settings.rigor, Rigor::Conservative);
    assert_eq!(editor.worker.config(), app.editor.worker.config());

    // A damaged entry in the file does nothing.
    let mut app = typing(&[]);
    app.editor.settings.substitutions = vec![(String::new(), "x".into())];
    app.send(Message::Rigor(Rigor::Strict));
    app.type_in("a b ");
    assert_eq!(app.text(), "a b ");
}

#[test]
fn every_control_has_a_key() {
    let mut app = App::new();
    app.paste("teh teh wrod");
    let mut window = Window::new(app);
    window.press(ctrl_shift("L", Code::KeyL));
    window.keys("teh");
    window.press(f(Named::Enter, Code::Enter));
    window.keys("the");
    window.press(f(Named::Enter, Code::Enter));
    let settings = |window: &Window| window.app.editor.settings.clone();
    assert_eq!(
        settings(&window).substitutions,
        [("teh".into(), "the".into())]
    );
    assert_eq!(window.text(), "teh teh wrod", "the fields took the keys");

    window.press(ctrl_shift("Y", Code::KeyY));
    assert!(settings(&window).autocorrect);
    window.press(ctrl("g", Code::KeyG));
    assert_eq!(settings(&window).rigor, Rigor::Strict);
    window.press(f(Named::F4, Code::F4));
    assert_eq!(window.app.editor.list, List::Rules);
    window.press(f(Named::F2, Code::F2));
    window.press(ctrl_shift("K", Code::KeyK));
    assert_eq!(settings(&window).disabled_rules, ["ModalOf"]);
    window.press(ctrl_shift("K", Code::KeyK));
    assert!(settings(&window).disabled_rules.is_empty());
    for _ in 0..7 {
        window.press(f(Named::F4, Code::F4));
    }
    window.press(ctrl_shift("K", Code::KeyK));
    assert!(settings(&window).substitutions.is_empty());
    window.press(escape());

    let entries: [(&str, &str, &[&str]); 3] = [
        ("teh", "SpellCheck", &["the"]),
        ("teh", "SpellCheck", &["the"]),
        ("wrod", "AnA", &["word"]),
    ];
    report(&mut window.app, &entries);
    window.app.editor.session.analysis.findings[2].manual_only = false;
    window.press(ctrl_shift("A", Code::KeyA));
    assert!(previewing(&window.app));
    window.press(escape());
    assert!(!previewing(&window.app));
    window.press(ctrl_shift("A", Code::KeyA));
    window.press(ctrl_shift("A", Code::KeyA));
    assert_eq!(window.text(), "teh teh word");
    window.press(ctrl("z", Code::KeyZ));
    report(&mut window.app, &entries);
    window.press(f8());
    window.press(ctrl_shift("I", Code::KeyI));
    assert_eq!(found(&window.app), ["wrod"]);
    window.press(f8());
    window.press(ctrl_shift("T", Code::KeyT));
    assert_eq!(settings(&window).disabled_rules, ["AnA"]);
}
