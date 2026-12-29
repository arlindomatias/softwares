//! NAT-017: the action menu of the global shortcut, and reviews of one kind.

use iced::Point;
use nativefy_platform::Event;

use super::super::quick::Ask;
use super::review::{Window, checked, ctrl, ctrl_shift, escape, f, found, key, report};
use super::*;

/// An app with unsaved work and a bound shortcut, whose window has the focus.
fn ready() -> App {
    let mut app = App::new();
    app.send(Message::WindowFocus(true));
    app.editor.settings.global_shortcut = true;
    app.type_in("my draft");
    app.primary = Some("teh selected text".into());
    app.clipboard = Some("copied text".into());
    app
}

fn trigger(app: &mut App) {
    app.send(Message::Desktop(Event::Activated { token: None }));
    assert!(app.editor.actions);
}

fn digit(c: &str, code: Code) -> iced::Event {
    // As when the keys of the shortcut are still down.
    key(
        Key::Character(c.into()),
        code,
        Modifiers::CTRL | Modifiers::ALT,
    )
}

#[test]
fn each_choice_has_a_key_and_leaves_the_draft_alone() {
    let cases = [
        (f(Named::Enter, Code::Enter), "teh selected text", 1),
        (digit("1", Code::Digit1), "teh selected text", 1),
        (digit("2", Code::Digit2), "teh selected text", 1),
        (digit("3", Code::Digit3), "teh selected text", 1),
        (digit("4", Code::Digit4), "copied text", 1),
        (digit("5", Code::Digit5), "my draft", 0),
        (escape(), "my draft", 0),
    ];
    for (press, text, reads) in cases {
        let mut window = Window::new(ready());
        trigger(&mut window.app);
        // The draft gets none of the keys meant for the menu.
        window.keys("x7");
        assert!(window.app.editor.actions);
        assert_eq!((window.text(), window.app.reads), ("my draft", 0));
        window.press(press);
        assert!(!window.app.editor.actions);
        assert_eq!((window.text(), window.app.reads), (text, reads));
        assert_eq!(window.app.editor.quick.shown, reads == 1);
        assert_eq!(window.app.editor.main().document.text(), "my draft");
        assert!(window.app.editor.dirty());
        // Typing works again.
        window.keys("z");
        assert!(window.text().contains('z'));
    }
}

#[test]
fn the_menu_works_by_mouse_and_a_command_closes_it() {
    let mut app = ready();
    trigger(&mut app);
    let messages: Vec<Message> = {
        let mut ui = simulator(app.editor.view());
        ui.click("Analyze (1)").unwrap();
        ui.into_messages().collect()
    };
    messages.into_iter().for_each(|m| app.send(m));
    assert_eq!(app.text(), "teh selected text");

    let mut window = Window::new(app);
    trigger(&mut window.app);
    window.press(ctrl("b", Code::KeyB));
    assert!(!window.app.editor.actions && !window.app.editor.quick.shown);
    // A choice without the menu does nothing.
    window.app.send(Message::Choose(0));
    assert!(!window.app.editor.quick.shown);
    // A late input method cannot type behind the menu.
    trigger(&mut window.app);
    window.app.type_in("x");
    assert_eq!(window.text(), "my draft");
}

#[test]
fn the_menu_never_answers_a_prompt_that_it_covers() {
    let mut app = ready();
    app.send(Message::New);
    assert!(app.editor.prompt.is_some());
    trigger(&mut app);
    app.send(Message::Discard);
    assert_eq!(app.text(), "my draft");
    assert!(app.editor.prompt.is_some() && !app.editor.actions);

    // Edited Quick Review text is asked about, and the kind is remembered.
    app.send(Message::Cancel);
    trigger(&mut app);
    app.send(Message::Choose(0));
    app.type_in("my ");
    app.primary = Some("teh next".into());
    trigger(&mut app);
    app.send(Message::Choose(1));
    assert!(matches!(app.editor.quick.ask, Some(Ask::Replace(..))));
    assert_eq!(app.text(), "my teh selected text");
    app.send(Message::Discard);
    assert_eq!(app.text(), "teh next");
    report(
        &mut app,
        &[("teh", "SpellCheck", &["the"]), ("next", "AnA", &["x"])],
    );
    assert_eq!(found(&app), ["teh"]);
}

#[test]
fn work_that_finishes_leaves_the_menu_open() {
    let mut app = ready();
    let path = app.path("a.txt");
    app.send(Message::Save);
    let save = app.editor.update(Message::SavePicked(Some(path.clone())));
    trigger(&mut app);
    app.run(save);
    assert_eq!(read(&path), "my draft");
    assert!(app.editor.actions);
    app.send(Message::OpenMenu(Point::ORIGIN));
    assert!(!app.editor.actions);
}

#[test]
fn an_unreadable_selection_offers_the_clipboard() {
    let mut app = ready();
    app.primary = None;
    trigger(&mut app);
    app.send(Message::Choose(1));
    assert!(notice(&app).contains("Analyze clipboard"));
    app.send(Message::AnalyzeClipboard);
    assert_eq!(app.text(), "copied text");
    assert_eq!(app.editor.session.analysis.only(), None);
}

#[test]
fn one_kind_is_shown_opened_and_fixed_until_all_are_wanted() {
    let mut app = ready();
    app.primary = Some("An teh a wrod.".into());
    app.send(Message::ToggleSettings);
    trigger(&mut app);
    app.send(Message::Choose(1));
    let entries: [(&str, &str, &[&str]); 4] = [
        ("An", "AnA", &["A"]),
        ("teh", "SpellCheck", &["the big"]),
        ("a", "AnA", &["an"]),
        ("wrod", "SpellCheck", &["word"]),
    ];
    report(&mut app, &entries);
    assert_eq!(found(&app), ["teh", "wrod"]);
    // The first one is open, and nothing was applied.
    assert!(app.editor.session.popup && app.editor.session.analysis.active() == Some(0));
    assert_eq!(app.text(), "An teh a wrod.");
    assert!(app.editor.counts_line().contains("4 issues"));
    let status = app.editor.session.analysis.status();
    assert!(status.starts_with("Spelling: 2") && status.contains("2 of other kinds"));
    app.send(Message::Accept(0));
    assert_eq!(app.text(), "An the big a wrod.");

    // The hidden ones followed the edit. The selected one stays selected.
    app.send(Message::Step(true));
    let mut window = Window::new(app);
    window.press(ctrl_shift("F", Code::KeyF));
    let mut app = window.app;
    assert_eq!(found(&app), ["An", "a", "wrod"]);
    let analysis = &app.editor.session.analysis;
    assert_eq!(analysis.active_finding().unwrap().expected, "wrod");
    for finding in &analysis.findings {
        assert_eq!(app.text()[finding.range.clone()], finding.expected);
    }
    // A new text starts with every kind again, also while one is shown.
    app.send(Message::DiscardQuick);
    trigger(&mut app);
    app.send(Message::Choose(1));
    report(&mut app, &entries);
    assert_eq!(found(&app).len(), 2);
    app.send(Message::QuickSelection);
    report(&mut app, &entries);
    assert_eq!(found(&app).len(), 4);
    assert!(!app.editor.session.popup);
}

#[test]
fn the_first_issue_does_not_open_after_an_edit_or_a_setting_change() {
    let entries: [(&str, &str, &[&str]); 1] = [("teh", "SpellCheck", &["the"])];
    let mut app = ready();
    trigger(&mut app);
    app.send(Message::Choose(1));
    app.type_in("Oh ");
    report(&mut app, &entries);
    assert!(!app.editor.session.popup);
    assert_eq!(found(&app), ["teh"]);

    // The other view is not disturbed.
    app.send(Message::DiscardQuick);
    trigger(&mut app);
    app.send(Message::Choose(1));
    app.send(Message::ToggleQuick);
    app.send(Message::Edit(Action::Move(Motion::DocumentEnd)));
    app.type_in(" teh");
    report(&mut app, &entries);
    assert!(!app.editor.session.popup);
    assert_eq!(app.editor.session.analysis.only(), None);
}

#[test]
fn the_real_checker_sorts_both_kinds() {
    for (choice, kept, other) in [(1, "wrod", "an"), (2, "an", "wrod")] {
        let mut checked = checked(ready());
        checked.app.primary = Some("We saw an cell and a wrod.".into());
        trigger(&mut checked.app);
        checked.app.send(Message::Choose(choice));
        checked.settle();
        let shown: Vec<String> = checked.found().iter().map(ToString::to_string).collect();
        assert!(
            shown
                .iter()
                .any(|t| t.contains(kept) || kept.contains(t.as_str())),
            "{shown:?}"
        );
        assert!(
            !shown.iter().any(|t| other.contains(t.as_str())),
            "{shown:?}"
        );
        assert!(checked.app.editor.session.popup);
        checked.app.send(Message::ShowAll);
        assert!(found(&checked.app).len() > shown.len());
    }
}
