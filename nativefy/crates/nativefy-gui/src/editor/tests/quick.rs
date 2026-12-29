//! NAT-017: Quick Review beside the editor. The system selections are the
//! synthetic ones of `App`.

use iced::keyboard::key::{Code, Named};

use super::super::quick::Ask;
use super::review::{Window, checked, ctrl, ctrl_shift, escape, f8, found, key, report};
use super::*;

/// An app whose window has the focus.
fn focused() -> App {
    let mut app = App::new();
    app.send(Message::WindowFocus(true));
    app
}

fn select_text(app: &mut App, text: &str) {
    app.primary = Some(text.to_owned());
    app.send(Message::QuickSelection);
}

fn copy_from_clipboard(app: &mut App, text: &str) {
    app.clipboard = Some(text.to_owned());
    app.send(Message::AnalyzeClipboard);
}

fn shown(app: &App) -> bool {
    app.editor.quick.shown
}

fn hint(app: &App) -> bool {
    notice(app).contains("Analyze clipboard")
}

#[test]
fn each_view_keeps_its_text_history_caret_and_state() {
    let mut app = focused();
    let path = app.file("a.txt", "main line\r\nsecond\r\n");
    app.open(&path);
    app.act(Action::Move(Motion::End));
    app.type_in("!");
    let id = app.editor.session.document.id();

    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "");
    assert_eq!(app.editor.title(), "• Quick Review - Nativefy");
    app.send(Message::Undo);
    app.type_in("quick one");
    app.act(Action::Move(Motion::Home));
    app.type_in("a ");
    app.send(Message::Undo);
    assert_eq!(app.text(), "quick one");

    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "main line!\r\nsecond\r\n");
    assert_eq!(app.editor.session.document.id(), id);
    assert_eq!(app.editor.title(), "• a.txt - Nativefy");
    assert_eq!(app.editor.file.as_ref().unwrap().path(), path);
    // The caret stayed after the typed mark.
    app.type_in("?");
    assert_eq!(app.text(), "main line!?\r\nsecond\r\n");
    app.send(Message::Undo);
    app.send(Message::Undo);
    assert_eq!(app.text(), "main line\r\nsecond\r\n");
    assert!(!app.editor.dirty());
    // Undo of the editor ran out without touching Quick Review.
    app.send(Message::Undo);

    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "quick one");
    app.type_in("x ");
    assert_eq!(app.text(), "x quick one");
    for left in ["quick one", "quick ", ""] {
        app.send(Message::Undo);
        assert_eq!(app.text(), left);
    }
    app.send(Message::Redo);
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "main line\r\nsecond\r\n");
    assert_eq!(read(&path), "main line\r\nsecond\r\n");
}

#[test]
fn quick_review_is_never_saved() {
    let mut app = focused();
    app.send(Message::ToggleQuick);
    app.type_in("temporary");
    for message in [Message::Save, Message::SaveAs, Message::New, Message::Open] {
        app.send(message);
        assert!(!app.editor.picking && app.editor.prompt.is_none());
        assert_eq!(app.text(), "temporary");
        assert!(notice(&app).contains("never saved"), "{}", notice(&app));
    }
    assert!(fs::read_dir(app.folder.path()).unwrap().next().is_none());
}

#[test]
fn file_work_of_the_editor_ignores_the_visible_quick_review() {
    // A save that finishes while Quick Review is shown.
    let mut app = focused();
    let path = app.file("a.txt", "one");
    app.open(&path);
    app.type_in("main ");
    let save = app.editor.update(Message::Save);
    app.send(Message::ToggleQuick);
    app.type_in("quick");
    app.run(save);
    assert_eq!(read(&path), "main one");
    assert!(shown(&app) && !app.editor.dirty());
    assert_eq!(app.text(), "quick");

    // A save dialog answered while Quick Review is shown.
    let mut app = focused();
    app.type_in("draft");
    app.send(Message::Save);
    app.send(Message::ToggleQuick);
    app.type_in("quick");
    app.send(Message::SavePicked(Some(app.path("b.txt"))));
    assert_eq!(read(&app.path("b.txt")), "draft");

    // A load that finishes then. Only the editor gets the file.
    let other = app.file("c.txt", "loaded");
    app.send(Message::ToggleQuick);
    let load = app.editor.update(Message::OpenPicked(Some(other)));
    app.send(Message::ToggleQuick);
    app.run(load);
    assert_eq!(app.text(), "quick");
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "loaded");
    assert!(!app.editor.dirty());

    // A conflict brings the editor and its prompt forward.
    app.type_in("x");
    fs::write(app.path("c.txt"), "theirs").unwrap();
    let save = app.editor.update(Message::Save);
    app.send(Message::ToggleQuick);
    app.run(save);
    assert!(!shown(&app));
    assert_eq!(app.editor.prompt, Some(Prompt::Conflict));
}

#[test]
fn new_text_never_replaces_edits_silently() {
    let arrivals: [fn(&mut App, &str); 2] = [select_text, copy_from_clipboard];
    for arrive in arrivals {
        let mut app = focused();
        // Without edits the text is replaced at once.
        arrive(&mut app, "first");
        arrive(&mut app, "second");
        assert_eq!((app.text(), &app.editor.quick.ask), ("second", &None));

        app.type_in("my ");
        let ask = |app: &mut App| {
            arrive(app, "third");
            assert!(matches!(app.editor.quick.ask, Some(Ask::Replace(..))));
            assert_eq!(app.text(), "my second");
            // Nothing changes while the prompt waits.
            app.type_in("z");
            app.send(Message::Undo);
            assert_eq!(app.text(), "my second");
        };
        ask(&mut app);
        app.send(Message::Cancel);
        assert_eq!((app.text(), &app.editor.quick.ask), ("my second", &None));

        ask(&mut app);
        app.send(Message::Discard);
        assert_eq!(app.text(), "third");

        app.type_in("new ");
        arrive(&mut app, "fourth");
        // The newest text is the one that waits.
        arrive(&mut app, "fifth");
        app.send(Message::CopyQuick);
        assert_eq!(app.clipboard.as_deref(), Some("new third"));
        assert_eq!(app.text(), "fifth");

        // Copied text holds no unsaved edit.
        app.type_in("a");
        app.send(Message::CopyQuick);
        arrive(&mut app, "sixth");
        assert_eq!((app.text(), &app.editor.quick.ask), ("sixth", &None));
    }
}

#[test]
fn closing_never_loses_an_edited_quick_review() {
    // Seen from the editor, which is clean.
    let mut app = focused();
    app.send(Message::ToggleQuick);
    app.type_in("edit");
    app.send(Message::ToggleQuick);
    app.send(Message::CloseRequested);
    assert!(!app.closed && shown(&app));
    assert!(app.editor.quick.ask == Some(Ask::Close));
    app.send(Message::CloseRequested);
    assert!(!app.closed);
    app.send(Message::Cancel);
    assert_eq!((app.text(), app.closed), ("edit", false));

    // Copy keeps the window, so the clipboard can be pasted.
    app.send(Message::CloseRequested);
    app.send(Message::CopyQuick);
    assert_eq!(app.clipboard.as_deref(), Some("edit"));
    assert!(!app.closed && notice(&app).contains("Paste it before closing"));
    app.send(Message::CloseRequested);
    assert!(app.closed);

    // Discard goes on to the unsaved work of the editor.
    let mut app = focused();
    app.type_in("draft");
    app.send(Message::ToggleQuick);
    app.type_in("edit");
    app.send(Message::CloseRequested);
    app.send(Message::Discard);
    assert!(!app.closed && !shown(&app));
    assert!(matches!(app.editor.prompt, Some(Prompt::Unsaved(_))));
    assert_eq!(app.text(), "draft");
    app.send(Message::Discard);
    assert!(app.closed);

    // Edits made while the editor prompt waits still count.
    let mut app = focused();
    app.type_in("draft");
    app.send(Message::CloseRequested);
    app.send(Message::ToggleQuick);
    app.type_in("edit");
    // Answers in Quick Review do not answer the editor prompt.
    app.send(Message::Discard);
    app.send(Message::Cancel);
    assert!(app.editor.prompt.is_some());
    app.send(Message::ToggleQuick);
    app.send(Message::Discard);
    assert!(!app.closed && app.editor.quick.ask == Some(Ask::Close));
    assert_eq!(app.text(), "edit");

    // So does a close that waits for a save.
    let mut app = focused();
    let path = app.file("a.txt", "");
    app.open(&path);
    app.type_in("one");
    let save = app.editor.update(Message::Save);
    app.send(Message::CloseRequested);
    app.send(Message::ToggleQuick);
    app.type_in("edit");
    app.run(save);
    assert!(!app.closed && app.editor.quick.ask == Some(Ask::Close));
    assert_eq!(read(&path), "one");
}

#[test]
fn an_empty_or_unreadable_selection_opens_quick_review_with_a_hint() {
    for primary in [None, Some(""), Some(" \r\n\t")] {
        let mut app = focused();
        app.primary = primary.map(str::to_owned);
        app.send(Message::QuickSelection);
        assert!(shown(&app) && hint(&app), "{primary:?}: {}", notice(&app));
        assert_eq!((app.text(), app.reads), ("", 1));

        // Text that was there stays, without a claim about its source.
        copy_from_clipboard(&mut app, "kept");
        assert!(app.editor.quick_location().starts_with("Clipboard"));
        app.send(Message::QuickSelection);
        assert_eq!(app.text(), "kept");
        assert!(app.editor.quick_location().starts_with("Temporary"));
    }
    let mut app = focused();
    app.send(Message::AnalyzeClipboard);
    assert!(shown(&app) && notice(&app).contains("holds no text"));
    select_text(&mut app, "from there");
    assert!(app.editor.quick_location().starts_with("Current selection"));
}

#[test]
fn incoming_text_has_the_limits_of_paste_and_keeps_its_bytes() {
    let mut app = focused();
    select_text(&mut app, "kept");
    for bad in ["a\0", "a\u{1C}", "a\u{85}", "a\u{2029}"] {
        select_text(&mut app, bad);
        assert!(notice(&app).contains("NUL"), "{bad:?}");
        assert_eq!(app.text(), "kept");
    }
    copy_from_clipboard(&mut app, &"x".repeat(MAX_BYTES - 2));
    assert!(notice(&app).contains("1 MiB"));
    assert_eq!(app.text(), "kept");
    let most = "x".repeat(MAX_BYTES - 3);
    copy_from_clipboard(&mut app, &most);
    assert_eq!(app.text().len(), most.len());

    let mixed = "é 👨\u{200D}👩‍👧 cafe\u{301}\r\ntwo\nthree\rfour\r\n";
    copy_from_clipboard(&mut app, mixed);
    assert_eq!(app.text(), mixed);
    // Enter uses the dominant ending, as after Open.
    app.act(Action::Move(Motion::DocumentEnd));
    app.act(Action::Edit(Edit::Enter));
    assert_eq!(app.text(), format!("{mixed}\r\n"));
}

#[test]
fn accept_then_copy_gives_the_corrected_text_exactly() {
    let source = "é 👨\u{200D}👩‍👧 saw teh cell.\r\n\nThen teh end.\r";
    let fixed = "é 👨\u{200D}👩‍👧 saw the cell.\r\n\nThen teh end.\r";
    let mut app = focused();
    app.type_in("main");
    select_text(&mut app, source);
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    app.send(Message::Card(0));
    app.send(Message::Accept(0));
    app.send(Message::CopyQuick);
    assert_eq!(app.clipboard.as_deref(), Some(fixed));
    app.send(Message::Undo);
    assert_eq!(app.text(), source);
    app.send(Message::Redo);
    app.send(Message::ToggleQuick);
    app.send(Message::Undo);
    assert_eq!(app.text(), "");
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), fixed);

    app.send(Message::DiscardQuick);
    assert_eq!(app.text(), "");
    app.send(Message::Undo);
    assert_eq!(app.text(), "", "discarded text does not come back");
    app.send(Message::CopyQuick);
    assert_eq!(app.clipboard.as_deref(), Some(fixed), "nothing to copy");
}

#[test]
fn the_selection_is_read_once_and_only_with_focus() {
    let mut app = App::new();
    app.primary = Some("selected".into());
    // The task would wait for the focus. Its message is sent by hand.
    let _ = app.editor.update(Message::QuickSelection);
    assert!(shown(&app) && notice(&app).contains("focus"));
    let request = 1;
    app.send(Message::ReadSelection(request + 1));
    assert_eq!(app.reads, 0);
    app.send(Message::WindowFocus(true));
    assert_eq!((app.text(), app.reads), ("selected", 1));
    app.send(Message::WindowFocus(false));
    app.send(Message::WindowFocus(true));
    app.send(Message::FocusTimeout(request));
    assert_eq!((app.reads, notice(&app)), (1, ""));

    // No focus in time gives the hint and never reads later.
    app.send(Message::WindowFocus(false));
    let _ = app.editor.update(Message::QuickSelection);
    app.send(Message::FocusTimeout(request));
    assert!(notice(&app).contains("focus"), "an old timeout");
    app.send(Message::FocusTimeout(request + 1));
    assert!(hint(&app));
    app.send(Message::WindowFocus(true));
    assert_eq!(app.reads, 1);

    // Going back to the editor cancels the wait.
    app.send(Message::WindowFocus(false));
    let _ = app.editor.update(Message::QuickSelection);
    app.send(Message::ToggleQuick);
    app.send(Message::WindowFocus(true));
    assert!(!shown(&app) && app.reads == 1);
}

#[test]
fn a_file_given_from_outside_opens_like_open() {
    let mut app = focused();
    let first = app.file("a.txt", "first");
    let second = app.file("b.txt", "second");
    app.send(Message::ToggleQuick);
    app.type_in("quick");
    app.send(Message::OpenFile(first.clone()));
    assert!(!shown(&app));
    assert_eq!(app.text(), "first");

    app.type_in("x");
    app.send(Message::OpenFile(second.clone()));
    assert!(matches!(app.editor.prompt, Some(Prompt::Unsaved(_))));
    assert_eq!(app.text(), "xfirst");
    // A second one does not replace the waiting one.
    app.send(Message::OpenFile(first));
    assert!(notice(&app).contains("open the file again"));
    app.send(Message::Discard);
    assert_eq!(app.text(), "second");
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "quick");
}

#[test]
fn a_report_never_crosses_to_the_other_view() {
    let mut app = focused();
    app.paste("teh main");
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    let document = &app.editor.session.document;
    let late = Report {
        document: document.id(),
        revision: document.revision(),
        generation: document.generation(),
        outcome: Outcome::Failed,
    };
    select_text(&mut app, "teh quick");
    assert!(found(&app).is_empty());
    app.send(Message::Analyzed(late));
    assert_eq!(app.editor.session.analysis.status(), "Checking…");
    app.send(Message::Accept(0));
    assert_eq!(app.text(), "teh quick");
}

#[test]
fn switching_views_gives_the_results_of_the_visible_text() {
    let mut app = focused();
    app.paste("We saw teh cell.");
    let mut checked = checked(app);
    assert_eq!(checked.found(), ["teh"]);
    select_text(&mut checked.app, "It was a wrod.");
    checked.settle();
    assert_eq!(checked.found(), ["wrod"]);
    checked.app.send(Message::ToggleQuick);
    assert_eq!(checked.status(), "1 possible issue found.");
    assert_eq!(checked.found(), ["teh"]);

    // Leaving before a result arrives does not lose it.
    checked.app.type_in(" Agin.");
    checked.app.send(Message::ToggleQuick);
    assert_eq!(checked.found(), ["wrod"]);
    checked.app.type_in("Teh ");
    checked.app.send(Message::ToggleQuick);
    checked.settle();
    assert_eq!(checked.found(), ["teh", "Agin"]);
    checked.app.send(Message::ToggleQuick);
    checked.settle();
    assert_eq!(checked.found(), ["Teh", "wrod"]);

    // A full check rechecks the visible text, not the last one submitted.
    checked.app.send(Message::ToggleQuick);
    checked.app.send(Message::CheckAll);
    checked.settle();
    assert_eq!(checked.found(), ["teh", "Agin"]);

    // Pausing and the dialect are shared.
    checked.app.send(Message::TogglePause);
    checked.app.send(Message::ToggleQuick);
    assert_eq!(checked.status(), "Checking paused.");
    checked.app.send(Message::TogglePause);
    checked.settle();
    checked.app.send(Message::Dialect(Dialect::EnGb));
    checked.settle();
    checked.app.send(Message::ToggleQuick);
    assert!(found(&checked.app).is_empty());
    checked.settle();
    assert_eq!(checked.found(), ["teh", "Agin"]);
    assert_eq!(
        checked.app.editor.worker.config().dialect,
        nativefy_engine::Dialect::British
    );
}

#[test]
fn ignores_counts_and_popup_belong_to_one_view() {
    let mut app = focused();
    app.paste("teh one");
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    app.send(Message::Card(0));
    app.send(Message::Ignore);
    select_text(&mut app, "teh two words here");
    assert!(app.editor.counts_line().starts_with("4 words"));
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    assert_eq!(found(&app), ["teh"], "ignored only in the editor");
    app.send(Message::Card(0));
    app.send(Message::ToggleQuick);
    assert!(app.editor.counts_line().starts_with("2 words"));
    assert!(!app.editor.session.popup);
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    assert!(found(&app).is_empty());
    app.send(Message::ToggleQuick);
    assert!(app.editor.session.popup && app.editor.session.analysis.active() == Some(0));
}

/// Messages of a click on the button with this label.
fn click(app: &mut App, label: &str) {
    let messages: Vec<Message> = {
        let mut ui = iced_test::Simulator::with_size(
            iced::Settings::default(),
            iced::Size::new(1600.0, 800.0),
            app.editor.view(),
        );
        ui.click(label).expect(label);
        ui.into_messages().collect()
    };
    assert_eq!(messages.len(), 1, "{label}");
    messages.into_iter().for_each(|m| app.send(m));
}

#[test]
fn every_action_works_by_mouse() {
    let mut app = focused();
    app.primary = Some("selected".into());
    app.clipboard = Some("copied".into());
    click(&mut app, "Quick Review (Ctrl+B)");
    click(&mut app, "Check selection (Ctrl+Shift+B)");
    assert_eq!(app.text(), "selected");
    click(&mut app, "Analyze clipboard (Ctrl+Shift+V)");
    assert_eq!(app.text(), "copied");
    click(&mut app, "Check selection (Ctrl+Shift+B)");
    assert_eq!(app.text(), "selected");
    app.type_in("my ");
    click(&mut app, "Analyze clipboard (Ctrl+Shift+V)");
    click(&mut app, "Cancel (Esc)");
    assert_eq!(app.text(), "my selected");
    click(&mut app, "Copy corrected text (Ctrl+Shift+C)");
    assert_eq!(app.clipboard.as_deref(), Some("my selected"));
    app.type_in("a");
    app.clipboard = Some("copied".into());
    click(&mut app, "Analyze clipboard (Ctrl+Shift+V)");
    click(&mut app, "Copy (Ctrl+Shift+C)");
    assert_eq!(app.text(), "copied");
    app.type_in("b");
    click(&mut app, "Check selection (Ctrl+Shift+B)");
    click(&mut app, "Discard (Ctrl+D)");
    assert_eq!(app.text(), "selected");
    click(&mut app, "Discard (Ctrl+Shift+X)");
    assert_eq!(app.text(), "");
    click(&mut app, "Editor (Ctrl+B)");
    assert!(!shown(&app));
    click(&mut app, "Quick Review (Ctrl+B)");
    assert!(shown(&app));
}

#[test]
fn every_action_has_a_key_and_typing_keeps_its_place() {
    let toggle = || ctrl("b", Code::KeyB);
    for in_editor in [true, false] {
        let mut app = focused();
        app.primary = Some("selected".into());
        app.clipboard = Some("copied".into());
        if !in_editor {
            app.operations.clear();
        }
        let mut window = Window::new(app);
        window.press(ctrl_shift("B", Code::KeyB));
        assert_eq!(window.app.text(), "selected");
        window.press(ctrl_shift("V", Code::KeyV));
        assert_eq!(window.app.text(), "copied");
        window.app.act(Action::Move(Motion::DocumentEnd));
        window.keys("1");
        window.press(ctrl_shift("V", Code::KeyV));
        window.press(escape());
        assert_eq!(window.app.text(), "copied1", "{in_editor}");
        window.press(ctrl_shift("V", Code::KeyV));
        window.press(ctrl_shift("C", Code::KeyC));
        assert_eq!(window.app.clipboard.as_deref(), Some("copied1"));
        assert_eq!(window.app.text(), "copied");
        window.keys("2");
        window.press(ctrl_shift("B", Code::KeyB));
        window.press(ctrl("d", Code::KeyD));
        assert_eq!(window.app.text(), "selected");

        // The caret of each view and the focus survive a switch.
        window.app.act(Action::Move(Motion::DocumentStart));
        window.press(toggle());
        window.keys("main");
        window.press(key(
            Key::Named(Named::ArrowLeft),
            Code::ArrowLeft,
            Modifiers::empty(),
        ));
        window.press(toggle());
        window.keys("q");
        assert_eq!(window.app.text(), "qselected");
        window.press(toggle());
        window.keys("-");
        assert_eq!(window.app.text(), "mai-n");
        window.press(toggle());
        window.press(ctrl_shift("X", Code::KeyX));
        assert_eq!(window.app.text(), "");
        window.keys("z");
        assert_eq!(window.app.text(), "z");

        report(&mut window.app, &[("z", "SpellCheck", &["a"])]);
        window.press(f8());
        window.press(ctrl("1", Code::Digit1));
        assert_eq!(window.app.text(), "a");
    }
}

#[test]
fn each_view_keeps_its_scroll_position() {
    let mut app = focused();
    let path = app.file("a.txt", &"A line of text.\n".repeat(200));
    app.open(&path);
    let mut window = Window::sized(app, 1100.0, 600.0);
    let click_caret = |window: &mut Window| {
        let center = window.screen.bounds(&window.app.editor, EDITOR_ID).center();
        window.click(center);
        window.app.editor.session.content.cursor().position
    };
    window.app.act(Action::Scroll { lines: 100 });
    window.draw();
    let before = click_caret(&mut window);
    window.press(ctrl("b", Code::KeyB));
    window.keys("short");
    window.press(ctrl("b", Code::KeyB));
    assert_eq!(click_caret(&mut window), before);
    assert!(before.line > 90, "{before:?}");
}
