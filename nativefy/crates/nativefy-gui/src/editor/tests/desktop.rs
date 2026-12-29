//! The global shortcut and later launches. No test uses the real session bus.

use iced::keyboard::Modifiers;
use iced::keyboard::key::Code;
use nativefy_platform::{Event, Launch, Platform, Reason, ShortcutState, Start};

use super::*;

/// A platform without a bus. Binding answers `NoSessionBus`.
fn platform() -> (Platform, nativefy_platform::Events) {
    let launch = Launch {
        bus_address: Some("unix:path=/nonexistent/bus".into()),
        ..Launch::default()
    };
    match nativefy_platform::start(launch) {
        Start::Run(platform, events) => (platform, events),
        Start::Forwarded => panic!("no bus, so nothing to forward to"),
    }
}

fn press(app: &mut App) {
    app.send(Message::Desktop(Event::Activated { token: None }));
}

fn answer(app: &mut App, state: ShortcutState) -> String {
    app.send(Message::Desktop(Event::Shortcut(state)));
    app.editor.shortcut_line()
}

#[test]
fn the_desktop_is_asked_only_after_the_user_turns_it_on() {
    let mut app = App::new();
    let (platform, events) = platform();
    app.editor.connect(platform.clone());
    assert!(events.try_recv().is_err());
    // Not bound, so a press changes nothing.
    press(&mut app);
    assert!(!app.editor.quick.shown);

    app.send(Message::ToggleSettings);
    let messages: Vec<Message> = {
        let mut ui = simulator(app.editor.view());
        ui.click("Global shortcut: off").unwrap();
        ui.into_messages().collect()
    };
    messages.into_iter().for_each(|m| app.send(m));
    let state = ShortcutState::Unavailable(Reason::NoSessionBus);
    assert_eq!(events.try_recv(), Ok(Event::Shortcut(state.clone())));
    assert!(answer(&mut app, state).contains("no-session-bus"));

    // The next start asks again by itself.
    let (mut again, _) = Editor::boot(Ok(dirs(&app.folder)));
    again.connect(platform);
    assert!(events.try_recv().is_ok());

    app.send(Message::ToggleShortcut);
    assert!(!app.editor.settings.global_shortcut && events.try_recv().is_err());
    // A late answer does not claim that the shortcut works.
    let line = answer(&mut app, ShortcutState::Bound("Ctrl+Alt+A".into()));
    assert!(!line.contains("Ready"), "{line}");
}

#[test]
fn a_press_opens_quick_review_and_leaves_the_document_alone() {
    let mut app = App::new();
    app.type_in("my draft");
    app.send(Message::WindowFocus(true));
    app.send(Message::ToggleSettings);
    app.send(Message::ToggleShortcut);
    app.primary = Some("teh selected text".into());
    press(&mut app);
    // Nothing is read before the choice.
    assert_eq!((app.reads, app.text()), (0, "my draft"));
    app.send(Message::Choose(0));
    assert!(app.editor.quick.shown);
    assert_eq!(app.text(), "teh selected text");
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "my draft");
}

#[test]
fn a_refusal_turns_the_shortcut_off_for_the_next_start() {
    let mut app = App::new();
    app.send(Message::ToggleSettings);
    app.send(Message::ToggleShortcut);
    assert!(app.editor.shortcut_line().contains("Waiting"));
    assert!(answer(&mut app, ShortcutState::Bound("Keys".into())).contains("Ready: Keys"));
    assert!(answer(&mut app, ShortcutState::NotBound).contains("No key"));
    assert!(answer(&mut app, ShortcutState::Denied).contains("refused"));
    let (again, _) = Editor::boot(Ok(dirs(&app.folder)));
    assert!(!again.settings.global_shortcut);
}

#[test]
fn a_later_launch_opens_its_file_but_asks_about_unsaved_work() {
    let mut app = App::new();
    let path = app.file("b.txt", "other");
    let open = |path| Message::Desktop(Event::OpenRequested { path, token: None });
    app.send(Message::ToggleQuick);
    app.send(open(path.clone()));
    assert_eq!(app.text(), "other");
    app.type_in("x");
    let edited = app.text().to_owned();
    app.send(open(path));
    assert!(matches!(app.editor.prompt, Some(Prompt::Unsaved(_))));
    assert_eq!(app.text(), edited);
    app.send(Message::Desktop(Event::ShowRequested { token: None }));
    assert_eq!(app.text(), edited);
}

#[test]
fn the_shortcut_switch_has_a_key() {
    let found = shortcut(
        &Key::Character("g".into()),
        Physical::Code(Code::KeyG),
        Modifiers::CTRL | Modifiers::SHIFT,
    );
    assert!(matches!(found, Some(Message::ToggleShortcut)));
}
