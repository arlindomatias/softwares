//! NAT-017: the action menu of the global shortcut, and reviews of one kind.

use iced::Point;
use nativefy_platform::{AccessError, Event, Field, Origin, Selected};

use super::super::annotate::Label;
use super::super::quick::{Ask, Source};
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

/// The menu opened over that program, with a field that can be written to.
fn over(app: &mut App, name: &str) {
    app.send(Message::WindowFocus(false));
    let origin = Origin {
        app: Some(name.into()),
        protected: false,
        field: Some(Field::synthetic()),
    };
    app.send(Message::Located(origin));
    app.send(Message::WindowFocus(true));
}

/// Chooses an entry and answers as the program would.
fn answer(app: &mut App, choice: usize, found: Result<Selected, AccessError>) {
    // The real read of the synthetic field would fail.
    let _ = app.editor.update(Message::Choose(choice));
    let request = app.editor.quick.requests;
    let source = Source::Selection([None, Some(Label::Spelling)][choice]);
    app.send(Message::Read(request, source, found));
}

/// Starts the write without running it, then reports `result`.
fn write_back(app: &mut App, result: Result<(), AccessError>) {
    let _ = app.editor.update(Message::ReplaceOriginal);
    assert!(app.editor.quick.writing.is_some());
    assert!(app.editor.quick.target.is_none(), "one write only");
    app.send(Message::Replaced("kate".into(), result));
}

#[test]
fn a_verified_field_is_read_and_written_back_once() {
    let mut app = ready();
    over(&mut app, "kate");
    answer(&mut app, 1, Ok(Selected::synthetic("teh end")));
    // The system selection is another text and is not asked for.
    assert_eq!((app.text(), app.reads), ("teh end", 0));
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    assert_eq!(app.editor.session.analysis.only(), Some(Label::Spelling));
    app.send(Message::ReplaceOriginal);
    assert!(notice(&app).contains("the same"));
    app.send(Message::Accept(0));

    let mut window = Window::new(app);
    // The synthetic field does not answer, so nothing is written.
    window.press(ctrl_shift("E", Code::KeyE));
    let mut app = window.app;
    assert!(notice(&app).contains("does not answer"), "{}", notice(&app));
    assert_eq!(app.text(), "the end");
    assert!(app.editor.quick_dirty());
    app.send(Message::ReplaceOriginal);
    assert!(notice(&app).contains("cannot be written back"));

    // After a success the editor is back, with its draft.
    app.send(Message::DiscardQuick);
    over(&mut app, "kate");
    answer(&mut app, 0, Ok(Selected::synthetic("teh end")));
    app.type_in("x");
    app.send(Message::ToggleQuick);
    app.send(Message::ToggleQuick);
    write_back(&mut app, Ok(()));
    assert!(!app.editor.quick_dirty() && notice(&app).contains("two steps"));
}

#[test]
fn success_goes_back_to_how_it_was() {
    let mut app = ready();
    over(&mut app, "kate");
    answer(&mut app, 0, Ok(Selected::synthetic("teh")));
    app.type_in("x");
    write_back(&mut app, Ok(()));
    assert!(!app.editor.quick.shown);
    assert_eq!(app.text(), "my draft");
    assert!(app.editor.dirty());

    // From the tray, also when the shortcut is pressed twice.
    for choice in [Some(()), None] {
        let mut app = ready();
        app.editor.reachable = true;
        app.editor.tray_shown = true;
        app.send(Message::CloseRequested);
        app.send(Message::CloseRequested);
        assert!(app.editor.minimized);
        over(&mut app, "kate");
        over(&mut app, "kate");
        assert!(!app.editor.minimized);
        if choice.is_none() {
            app.send(Message::Cancel);
            assert!(app.editor.minimized, "Escape goes back too");
            continue;
        }
        answer(&mut app, 0, Ok(Selected::synthetic("teh")));
        app.type_in("x");
        write_back(&mut app, Ok(()));
        assert!(app.editor.minimized && !app.editor.quick_dirty());
        assert_eq!(app.editor.main().document.text(), "my draft");
    }

    // An edit made meanwhile keeps the window and stays unsaved.
    let mut app = ready();
    over(&mut app, "kate");
    answer(&mut app, 0, Ok(Selected::synthetic("teh")));
    app.type_in("x");
    let _ = app.editor.update(Message::ReplaceOriginal);
    app.type_in("y");
    app.send(Message::Replaced("kate".into(), Ok(())));
    assert!(app.editor.quick.shown && app.editor.quick_dirty());
}

#[test]
fn a_failed_write_keeps_the_text_and_says_why() {
    let cases = [
        (AccessError::Changed, "changed there"),
        (AccessError::ReadOnly, "read-only"),
        (AccessError::Refused, "refused"),
        (AccessError::Uncertain, "Look there first"),
    ];
    for (error, reason) in cases {
        let mut app = ready();
        over(&mut app, "kate");
        answer(&mut app, 0, Ok(Selected::synthetic("teh")));
        app.type_in("x");
        write_back(&mut app, Err(error));
        assert!(notice(&app).contains(reason), "{}", notice(&app));
        assert_eq!(app.text(), "xteh");
        assert!(app.editor.quick.shown && app.editor.quick_dirty());
    }
}

#[test]
fn a_target_never_belongs_to_another_text() {
    // While a prompt waits, the target waits with its text.
    let mut app = ready();
    over(&mut app, "kate");
    answer(&mut app, 0, Ok(Selected::synthetic("first")));
    app.type_in("my ");
    over(&mut app, "kwrite");
    answer(&mut app, 0, Ok(Selected::synthetic("second")));
    let target = |app: &App| app.editor.quick.target.as_ref().map(|t| t.app.clone());
    assert_eq!(target(&app).as_deref(), Some("kate"));
    // Unusable text changes neither.
    over(&mut app, "other");
    answer(&mut app, 0, Ok(Selected::synthetic("bad\0")));
    assert_eq!(target(&app).as_deref(), Some("kate"));
    app.send(Message::Discard);
    assert_eq!(app.text(), "second");
    assert_eq!(target(&app).as_deref(), Some("kwrite"));
    // The clipboard has no field.
    app.send(Message::AnalyzeClipboard);
    assert_eq!((app.text(), target(&app)), ("copied text", None));

    // Text typed after a discard was never there.
    over(&mut app, "kate");
    answer(&mut app, 0, Ok(Selected::synthetic("teh")));
    app.send(Message::DiscardQuick);
    app.type_in("mine");
    assert_eq!(target(&app), None);
    app.send(Message::DiscardQuick);
    app.send(Message::AnalyzeClipboard);

    // An answer that comes after another request is dropped.
    over(&mut app, "kate");
    let _ = app.editor.update(Message::Choose(0));
    let old = app.editor.quick.requests;
    over(&mut app, "kwrite");
    let source = Source::Selection(None);
    app.send(Message::Read(old, source, Ok(Selected::synthetic("late"))));
    assert_eq!((app.text(), target(&app)), ("copied text", None));
}

#[test]
fn an_empty_field_selection_is_not_replaced_by_an_old_one() {
    let mut app = ready();
    over(&mut app, "kate");
    answer(&mut app, 0, Err(AccessError::NothingSelected));
    assert_eq!((app.reads, app.text()), (0, ""));
    assert!(notice(&app).contains("Nothing is selected in kate"));
    // Any other failure falls back to the system selection.
    over(&mut app, "kate");
    answer(&mut app, 0, Err(AccessError::Unsupported));
    assert_eq!((app.reads, app.text()), (1, "teh selected text"));
    assert!(app.editor.quick.target.is_none());
}

#[test]
fn excluded_programs_and_password_fields_are_never_read() {
    let located = |app: &mut App, name: Option<&str>, protected| {
        let origin = Origin {
            app: name.map(str::to_owned),
            protected,
            field: None,
        };
        app.send(Message::Located(origin));
    };
    let refused = |app: &mut App| {
        app.send(Message::Choose(0));
        assert_eq!((app.reads, app.text()), (0, "my draft"));
        assert!(notice(app).contains("nothing is read"), "{}", notice(app));
    };
    let mut app = ready();
    located(&mut app, Some("keepassxc"), false);
    refused(&mut app);
    located(&mut app, Some("kate"), true);
    refused(&mut app);

    // The sixth entry excludes the program at hand.
    located(&mut app, Some("kate"), false);
    let mut window = Window::new(app);
    window.press(digit("6", Code::Digit6));
    let mut app = window.app;
    assert_eq!(app.editor.settings.excluded_apps, ["kate"]);
    assert_eq!(app.reads, 0);
    let (again, _) = Editor::boot(Ok(dirs(&app.folder)));
    assert_eq!(again.settings.excluded_apps, ["kate"]);
    located(&mut app, Some("kate"), false);
    refused(&mut app);
    // An unknown program could be that one.
    located(&mut app, None, false);
    refused(&mut app);
    app.send(Message::QuickSelection);
    assert_eq!(app.reads, 0);
    located(&mut app, Some("other"), false);
    app.send(Message::Choose(0));
    assert_eq!((app.reads, app.text()), (1, "teh selected text"));

    // The user can still ask for the clipboard, and take the choice back.
    located(&mut app, Some("kate"), false);
    app.send(Message::Choose(3));
    assert_eq!(app.text(), "copied text");
    app.send(Message::ToggleSettings);
    app.send(Message::List(List::Apps));
    app.send(Message::RemoveTerm(None));
    assert!(app.editor.settings.excluded_apps.is_empty());
}
