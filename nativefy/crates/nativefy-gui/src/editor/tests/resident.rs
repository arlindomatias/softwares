//! T04 and T08 for the program without its window. The desktop's answers are
//! sent as messages.

use nativefy_platform::{Event, TrayAction};

use super::super::quick::Ask;
use super::*;

/// A second launch would find this program, and a panel shows the icon.
pub(super) fn resident() -> App {
    let mut app = App::new();
    app.editor.reachable = true;
    app.send(Message::Desktop(Event::TrayShown(true)));
    app.editor.window = Some(window::Id::unique());
    app
}

fn tray(app: &mut App, action: TrayAction) {
    app.send(Message::Desktop(Event::Tray(action)));
}

fn close(app: &mut App) {
    app.send(Message::CloseRequested);
}

/// Unsaved text keeps a minimized window, so a logout finds one to close.
fn waits(app: &App) -> bool {
    app.editor.minimized && !app.editor.hidden && app.editor.window.is_some() && !app.closed
}

fn click(app: &mut App, name: &str) {
    let messages: Vec<Message> = {
        let mut ui = simulator(app.editor.view());
        ui.click(name).unwrap();
        ui.into_messages().collect()
    };
    messages.into_iter().for_each(|m| app.send(m));
}

#[test]
fn closing_hides_and_the_tray_brings_the_same_text_back() {
    let mut app = resident();
    let path = app.file("a.txt", "one\ntwo\nthree\n");
    app.open(&path);
    app.act(Action::Move(Motion::Down));
    app.act(Action::Move(Motion::End));
    app.type_in("!");
    app.send(Message::Save);
    let caret = app.editor.session.content.cursor().position;
    close(&mut app);
    assert!(app.editor.hidden && app.editor.window.is_none() && !app.closed);
    assert_eq!(app.editor.session.content.text().trim(), "", "layout freed");

    tray(&mut app, TrayAction::Open);
    assert!(!app.editor.hidden && app.editor.window.is_some());
    assert_eq!(app.text(), "one\ntwo!\nthree\n");
    assert_eq!(app.editor.session.content.cursor().position, caret);
    // The history came through, and a second Open changes nothing.
    let window = app.editor.window;
    tray(&mut app, TrayAction::Open);
    assert_eq!(app.editor.window, window);
    app.send(Message::Undo);
    assert_eq!(app.text(), "one\ntwo\nthree\n");
}

#[test]
fn unsaved_text_is_asked_about_and_can_wait_in_memory() {
    let mut app = resident();
    app.type_in("draft");
    close(&mut app);
    assert!(!app.editor.hidden && app.editor.prompt == Some(Prompt::Unsaved(Pending::Close)));
    click(&mut app, "Keep for later (Ctrl+W)");
    assert!(waits(&app) && app.editor.prompt.is_none());
    assert!(app.editor.tray_state().unsaved);
    app.send(Message::Desktop(Event::ShowRequested { token: None }));
    assert_eq!(app.text(), "draft");
    assert!(app.editor.dirty());

    // Quick Review waits in the same way.
    app.send(Message::ToggleQuick);
    app.type_in("edit");
    close(&mut app);
    assert!(!app.editor.hidden && app.editor.quick.ask == Some(Ask::Close));
    close(&mut app);
    assert!(waits(&app));
    tray(&mut app, TrayAction::Open);
    assert_eq!(app.text(), "edit");
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "draft");
}

/// Plasma closes every window at a logout and goes on once they are gone.
#[test]
fn a_logout_finds_a_window_and_asks_in_it() {
    for quick in [false, true] {
        let mut app = resident();
        let path = app.file("a.txt", "");
        app.open(&path);
        if quick {
            app.send(Message::ToggleQuick);
        }
        app.type_in("draft");
        close(&mut app);
        close(&mut app);
        assert!(waits(&app));
        let window = app.editor.window;
        close(&mut app);
        assert!(app.editor.asks() && !app.editor.hidden && !app.closed);
        assert_eq!(app.editor.window, window, "a new one would free the logout");
        app.send(Message::Discard);
        assert!(app.editor.hidden, "answered, so the logout goes on");
    }
}

#[test]
fn an_answer_to_the_prompt_is_kept_after_the_window_closed() {
    let mut app = resident();
    let path = app.file("a.txt", "on disk");
    app.open(&path);
    app.type_in("x");
    close(&mut app);
    app.send(Message::Discard);
    assert!(app.editor.hidden && !app.editor.dirty() && !app.closed);
    tray(&mut app, TrayAction::Open);
    assert_eq!(app.text(), "on disk");
    app.type_in("y");
    close(&mut app);
    app.send(Message::Save);
    assert!(app.editor.hidden);
    assert_eq!(read(&path), "yon disk");

    // Cancel stays, and the next close asks again.
    tray(&mut app, TrayAction::Open);
    app.type_in("z");
    close(&mut app);
    app.send(Message::Cancel);
    close(&mut app);
    assert!(!app.editor.hidden && app.editor.prompt.is_some());
}

#[test]
fn quitting_never_loses_hidden_work() {
    let mut app = resident();
    app.type_in("draft");
    app.send(Message::ToggleQuick);
    app.type_in("edit");
    close(&mut app);
    close(&mut app);
    assert!(waits(&app));
    tray(&mut app, TrayAction::Quit);
    assert!(!app.closed && !app.editor.hidden);
    assert!(app.editor.quick.ask == Some(Ask::Quit));
    // Closing again answers no question about quitting.
    close(&mut app);
    assert!(!app.closed && !app.editor.hidden);
    app.send(Message::Quit);
    app.send(Message::Discard);
    assert_eq!(app.text(), "draft");
    assert_eq!(app.editor.prompt, Some(Prompt::Unsaved(Pending::Quit)));
    app.send(Message::Discard);
    assert!(app.closed);

    let mut app = resident();
    close(&mut app);
    tray(&mut app, TrayAction::Quit);
    assert!(app.closed && app.editor.hidden, "nothing to ask about");
}

#[test]
fn a_cancelled_quit_keeps_what_was_answered_before() {
    let mut app = resident();
    app.type_in("draft");
    app.send(Message::Quit);
    app.send(Message::ToggleQuick);
    app.type_in("edit");
    app.send(Message::ToggleQuick);
    app.send(Message::Discard);
    assert!(!app.closed && app.editor.quick.ask == Some(Ask::Quit));
    app.send(Message::Cancel);
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "draft");
    assert!(app.editor.dirty());
}

#[test]
fn leaving_waits_for_a_save() {
    for (message, quits) in [(Message::Quit, true), (Message::CloseRequested, false)] {
        let mut app = resident();
        let path = app.file("a.txt", "");
        app.open(&path);
        app.type_in("one");
        let save = app.editor.update(Message::Save);
        app.send(message);
        assert!(!app.closed && !app.editor.hidden);
        app.run(save);
        assert_eq!((app.closed, app.editor.hidden), (quits, !quits));
        assert_eq!(read(&path), "one");
    }
}

#[test]
fn a_launch_with_a_file_reaches_the_hidden_program() {
    let mut app = resident();
    let path = app.file("b.txt", "other");
    let open = |path| Message::Desktop(Event::OpenRequested { path, token: None });
    close(&mut app);
    app.send(open(path.clone()));
    assert!(!app.editor.hidden);
    assert_eq!(app.text(), "other");

    app.type_in("x");
    close(&mut app);
    close(&mut app);
    app.send(open(path));
    assert!(!app.editor.hidden && app.editor.prompt.is_some());
    app.send(Message::Cancel);
    assert_eq!(app.text(), "xother");
}

#[test]
fn work_that_ends_without_a_window_is_shown() {
    let mut app = resident();
    app.send(Message::SaveAs);
    app.type_in("draft");
    close(&mut app);
    close(&mut app);
    assert!(waits(&app));
    app.send(Message::SavePicked(Some(app.path("missing/a.txt"))));
    assert!(
        !app.editor.minimized && app.editor.dirty(),
        "{}",
        notice(&app)
    );
    assert_eq!(app.text(), "draft");
}

#[test]
fn without_a_tray_the_window_stays_reachable() {
    let mut app = resident();
    app.send(Message::Desktop(Event::TrayShown(false)));
    assert!(app.editor.closing_line().contains("minimizes"));
    close(&mut app);
    let window = app.editor.window;
    assert!(!app.closed && !app.editor.hidden && window.is_some());
    // A new launch gets a new window, since a minimized one may stay away.
    let launch = || Message::Desktop(Event::ShowRequested { token: None });
    app.send(launch());
    assert!(!app.editor.hidden && app.editor.window.is_some_and(|w| Some(w) != window));
    // One that the user restored is kept.
    close(&mut app);
    app.send(Message::WindowFocus(true));
    let window = app.editor.window;
    app.send(launch());
    assert_eq!(app.editor.window, window);

    // Alone on the bus nobody could bring it back, so closing quits.
    let mut app = resident();
    app.editor.reachable = false;
    close(&mut app);
    assert!(app.closed);

    let mut app = resident();
    app.send(Message::ToggleSettings);
    click(&mut app, "Background");
    click(&mut app, "Keep running in the tray: on");
    assert!(!app.editor.settings.keep_running);
    close(&mut app);
    assert!(app.closed);
    let (again, _) = Editor::boot(Ok(dirs(&app.folder)));
    assert!(!again.settings.keep_running);
}

#[test]
fn the_menu_reads_the_clipboard_once_the_window_has_the_focus() {
    let mut app = resident();
    app.clipboard = Some("teh copied text".into());
    app.type_in("draft");
    close(&mut app);
    close(&mut app);
    tray(&mut app, TrayAction::AnalyzeClipboard);
    app.send(Message::WindowOpened);
    // The harness runs the timeout too, so the request ends without a focus.
    assert_eq!((app.reads, app.editor.hidden), (0, false));
    assert!(notice(&app).contains("clipboard"), "{}", notice(&app));

    app.send(Message::WindowFocus(true));
    tray(&mut app, TrayAction::AnalyzeClipboard);
    assert_eq!((app.reads, app.text()), (1, "teh copied text"));
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "draft");
}

#[test]
fn a_dialog_waits_for_the_new_window() {
    let mut app = resident();
    app.send(Message::ToggleQuick);
    close(&mut app);
    tray(&mut app, TrayAction::OpenFile);
    assert!(!app.editor.picking && !app.editor.quick.shown);
    app.send(Message::WindowOpened);
    assert!(app.editor.picking);
}

#[test]
fn the_menu_changes_settings_without_a_window() {
    let mut app = resident();
    app.type_in("colour");
    close(&mut app);
    close(&mut app);
    tray(&mut app, TrayAction::British(true));
    assert!(waits(&app) && app.editor.tray_state().british);
    tray(&mut app, TrayAction::PauseShortcut);
    assert!(!app.editor.shortcut_paused, "there is none to pause");
    app.editor.settings.global_shortcut = true;
    tray(&mut app, TrayAction::PauseShortcut);
    app.send(Message::Desktop(Event::Activated { token: None }));
    assert!(waits(&app), "a paused shortcut does nothing");
    tray(&mut app, TrayAction::PauseShortcut);
    app.send(Message::Desktop(Event::Activated { token: None }));
    assert!(!waits(&app) && app.editor.actions);
    // The tray asks for the clipboard itself, so the menu goes.
    tray(&mut app, TrayAction::AnalyzeClipboard);
    assert!(app.editor.quick.shown && !app.editor.actions);

    tray(&mut app, TrayAction::Settings);
    assert!(app.editor.side == Side::Settings);
    tray(&mut app, TrayAction::About);
    assert!(notice(&app).contains("MIT"));
}

#[test]
fn power_and_memory_choices_have_keys_and_are_kept() {
    let mut app = resident();
    // Only where they are shown.
    app.send(Message::TogglePowerSaving);
    assert!(!app.editor.settings.power_saving);
    app.send(Message::ToggleSettings);
    app.send(Message::TogglePowerSaving);
    app.send(Message::NextRelease);
    app.type_in("Three more words");
    assert_eq!(
        app.editor.session.counts.words, 0,
        "counted with the report"
    );
    let (again, _) = Editor::boot(Ok(dirs(&app.folder)));
    assert!(again.settings.power_saving);
    assert_eq!(again.settings.release, nativefy_settings::Release::Never);
}
