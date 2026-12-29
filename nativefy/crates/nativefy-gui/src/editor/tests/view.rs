//! Shortcuts, looks, the edit menu and focus mode.

use iced::mouse;
use nativefy_settings::{FontFamily, View};

use super::review::{Window, ctrl, ctrl_shift, escape, f, key, report, shift};
use super::*;

fn f4() -> iced::Event {
    f(Named::F4, Code::F4)
}

/// A window on the shortcuts page, with this command selected.
fn on_shortcuts(command: Command) -> Window {
    let mut app = App::new();
    app.paste("text");
    let mut window = Window::new(app);
    window.press(ctrl(",", Code::Comma));
    for _ in 0..5 {
        window.press(f4());
    }
    for _ in 0..command as usize {
        window.press(f(Named::F2, Code::F2));
    }
    window
}

fn change() -> iced::Event {
    ctrl_shift("K", Code::KeyK)
}

fn restarted(app: &App) -> Editor {
    Editor::boot(Ok(dirs(&app.folder))).0
}

#[test]
fn every_command_has_one_key_and_can_be_stored() {
    let keys = Keymap::default();
    for (at, &command) in Command::ALL.iter().enumerate() {
        let same_key = |c: &&Command| keys.of(**c) == keys.of(command);
        assert_eq!(
            Command::ALL.iter().filter(same_key).count(),
            1,
            "{command:?}"
        );
        let same_id = Command::ALL.iter().filter(|c| c.id() == command.id());
        assert_eq!(same_id.count(), 1, "{command:?}");
        assert_eq!(command as usize, at);
    }
    assert!(keys.stored().is_empty());
}

#[test]
fn a_key_is_changed_by_keyboard_kept_and_restored() {
    let mut window = on_shortcuts(Command::Undo);
    window.press(change());
    assert_eq!(window.app.editor.capturing, Some(Command::Undo));
    // Control on its own is only the start of a key.
    window.press(key(
        Key::Named(Named::Control),
        Code::ControlLeft,
        Modifiers::CTRL,
    ));
    window.press(f(Named::F6, Code::F6));
    assert_eq!(notice(&window.app), "Undo (F6)");
    assert_eq!(window.app.editor.capturing, None);
    window.press(ctrl("z", Code::KeyZ));
    assert_eq!(window.text(), "text");
    window.press(f(Named::F6, Code::F6));
    assert_eq!(window.text(), "");
    assert_eq!(restarted(&window.app).keys, window.app.editor.keys);

    window.press(change());
    window.press(f(Named::Backspace, Code::Backspace));
    assert_eq!(notice(&window.app), "Undo (Ctrl+Z)");
    assert_eq!(restarted(&window.app).keys, Keymap::default());
}

#[test]
fn a_conflicting_or_unusable_key_is_refused() {
    let mut window = on_shortcuts(Command::Undo);
    window.press(change());
    for (event, problem) in [
        (ctrl("s", Code::KeyS), "Ctrl+S belongs to “Save”."),
        (ctrl("c", Code::KeyC), "Ctrl+C is always the same."),
        (ctrl("1", Code::Digit1), "Ctrl+1 is always the same."),
        // A digit key without its digit still accepts a replacement.
        (ctrl("(", Code::Digit5), "Ctrl+( is always the same."),
        (
            key(Key::Character("a".into()), Code::KeyA, Modifiers::empty()),
            "Use Ctrl with a character, or a function key.",
        ),
    ] {
        window.press(event);
        assert_eq!(notice(&window.app), format!("Not changed. {problem}"));
        assert_eq!(window.app.editor.capturing, Some(Command::Undo));
    }
    assert_eq!(window.app.editor.keys, Keymap::default());
    assert_eq!(window.text(), "text");
    window.press(escape());
    assert_eq!(window.app.editor.capturing, None);
    assert_eq!(
        window.app.editor.side,
        Side::Settings,
        "only the wait ended"
    );
}

#[test]
fn all_keys_can_be_reset_at_once() {
    let mut window = on_shortcuts(Command::New);
    window.press(change());
    window.press(f(Named::F6, Code::F6));
    // The entry before the first is the last.
    window.press(shift(Named::F2, Code::F2));
    window.press(change());
    assert_eq!(window.app.editor.keys, Keymap::default());
    assert!(restarted(&window.app).settings.keys.is_empty());
}

#[test]
fn stored_keys_that_clash_or_are_unknown_are_reported() {
    let map = |pairs: &[(&str, &str)]| {
        let stored = pairs.iter().map(|(a, b)| (a.to_string(), b.to_string()));
        Keymap::load(&stored.collect())
    };
    for clash in [&[("save", "Ctrl+O")][..], &[("save", "F6"), ("open", "F6")]] {
        assert_eq!(map(clash), (Keymap::default(), true));
    }
    let (swapped, bad) = map(&[("save", "Ctrl+O"), ("open", "Ctrl+S")]);
    assert!(!bad);
    assert_eq!(swapped.of(Command::Save).to_string(), "Ctrl+O");
    for unusable in [
        "",
        "S",
        "Ctrl+",
        "ctrl+s",
        "F13",
        "F0",
        "F01",
        "Ctrl+C",
        "Ctrl+Shift+5",
        "Ctrl+ab",
    ] {
        assert_eq!(
            map(&[("save", unusable)]),
            (Keymap::default(), true),
            "{unusable}"
        );
    }
    assert!(map(&[("nothing", "F6")]).1);

    let mut app = App::new();
    app.editor.settings.keys = [("save".into(), "Ctrl+O".into())].into();
    let settings = app.editor.settings.clone();
    app.editor.store(settings);
    let again = restarted(&app);
    assert!(again.notice.unwrap().contains("shortcuts cannot be used"));
}

#[test]
fn a_changed_key_is_shown_and_an_unused_one_types_nothing() {
    let mut app = App::new();
    app.editor.settings.keys = [("zoom-in".into(), "F6".into())].into();
    let settings = app.editor.settings.clone();
    app.editor.store(settings);
    app.editor = restarted(&app);
    let mut window = Window::new(app);
    window.press(ctrl("=", Code::Equal));
    assert_eq!(
        (window.text(), window.app.editor.settings.view.zoom),
        ("", 100)
    );
    window.press(f(Named::F6, Code::F6));
    assert_eq!(window.app.editor.settings.view.zoom, 110);
}

#[test]
fn zoom_has_limits_and_a_way_back() {
    let mut window = Window::new(App::new());
    for _ in 0..20 {
        window.press(ctrl("+", Code::Equal));
    }
    assert_eq!(window.app.editor.scale(), 2.0);
    for _ in 0..20 {
        window.press(ctrl("-", Code::Minus));
    }
    assert_eq!(window.app.editor.scale(), 0.7);
    assert_eq!(restarted(&window.app).scale(), 0.7);
    window.press(ctrl("0", Code::Digit0));
    assert_eq!(window.app.editor.scale(), 1.0);
}

#[test]
fn every_look_is_reached_by_keyboard_and_comes_back() {
    let mut window = Window::new(App::new());
    window.press(ctrl(",", Code::Comma));
    window.press(f4());
    for option in 0..look::OPTIONS {
        let before = window.app.editor.settings.view;
        window.press(change());
        let changed = window.app.editor.settings.view;
        assert_ne!(changed, before, "{option}");
        assert_eq!(restarted(&window.app).settings.view, changed);
        for _ in 0..20 {
            if window.app.editor.settings.view == before {
                break;
            }
            window.press(change());
        }
        assert_eq!(window.app.editor.settings.view, before, "{option}");
        window.press(f(Named::F2, Code::F2));
    }
    assert_eq!(window.app.editor.settings.view, View::default());
}

#[test]
fn focus_mode_hides_everything_else_and_gives_it_back() {
    let mut window = Window::new(App::new());
    let narrow = window.origin();
    window.press(f(Named::F10, Code::F10));
    let wide = window.origin();
    assert!(wide.width > narrow.width + 250.0 && wide.height > narrow.height + 50.0);
    window.keys("still typing");
    assert_eq!(window.text(), "still typing");
    window.press(f(Named::F9, Code::F9));
    assert_eq!(window.app.editor.side, Side::Review);
    window.press(f(Named::F10, Code::F10));
    assert_eq!(window.origin(), narrow);
}

#[test]
fn line_numbers_stay_in_one_row_and_in_their_column() {
    use iced::advanced::text::Paragraph as _;
    for font in [FontFamily::Sans, FontFamily::Serif, FontFamily::Mono] {
        for font_size in [12, 28] {
            let view = View {
                font,
                font_size,
                line_numbers: true,
                ..View::default()
            };
            for line in [1, 9, 10, 88, 100, 4000, 88_888] {
                let look = look::Look::new(&view, line);
                let size = annotate::number(line, look).min_bounds();
                assert!(size.width <= look.gutter, "{font:?} {font_size} {line}");
                assert!(size.height < 1.5 * look.size, "{font:?} {font_size} {line}");
            }
        }
    }
}

#[test]
fn a_new_look_repaints_the_whole_window() {
    let mut window = Window::new(App::new());
    let mut before = window.screen.backdrop().0.border.color;
    for option in 1..look::OPTIONS {
        window.app.editor.next_option(option);
        window.draw();
        let after = window.screen.backdrop().0.border.color;
        assert_ne!(after, before, "{option}");
        before = after;
    }
}

#[test]
fn line_numbers_leave_clicks_and_underlines_in_place() {
    let mut app = App::new();
    app.paste(&"teh line\n".repeat(12));
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    app.editor.settings.view.line_numbers = true;
    let mut window = Window::new(app);
    let (_, underline) = window.underlines()[0];
    assert!(underline.x > window.origin().x + 20.0);
    window.click(underline.center());
    assert_eq!(window.active(), Some(0));
    assert!(window.caret() <= 3);
}

fn right_click(window: &mut Window, at: Point) {
    window.event(
        Some(at),
        iced::Event::Mouse(mouse::Event::ButtonPressed(mouse::Button::Right)),
    );
}

/// Clicks a text of the open menu.
fn choose(window: &mut Window, label: &str) {
    let at = window.screen.find(&window.app.editor, label);
    window.click(at);
}

#[test]
fn the_menu_edits_the_text() {
    let mut app = App::new();
    app.paste("one two");
    let mut window = Window::new(app);
    let at = window.origin().position() + iced::Vector::new(30.0, 15.0);
    right_click(&mut window, at);
    assert!(window.app.editor.menu.is_some() && window.caret() < 7);
    choose(&mut window, "Select all (Ctrl+A)");
    assert!(window.app.editor.menu.is_none());
    right_click(&mut window, at);
    choose(&mut window, "Cut (Ctrl+X)");
    assert_eq!(window.text(), "");
    right_click(&mut window, at);
    choose(&mut window, "Undo (Ctrl+Z)");
    assert_eq!(window.text(), "one two");
    window.app.send(Message::Pasted(Some("three ".into())));
    assert!(window.text().contains("three "));

    // Without a mouse. Escape closes only the menu.
    window.press(ctrl("f", Code::KeyF));
    window.press(f(Named::ContextMenu, Code::ContextMenu));
    assert!(window.app.editor.menu.is_some());
    window.press(escape());
    assert!(window.app.editor.menu.is_none() && window.app.editor.find.open);
    window.press(f(Named::ContextMenu, Code::ContextMenu));
    window.keys("x");
    assert!(window.app.editor.menu.is_none());
}

#[test]
fn the_menu_changes_nothing_under_a_prompt() {
    let mut app = App::new();
    app.paste("one");
    app.act(Action::SelectAll);
    app.send(Message::New);
    for clip in [Clip::Cut, Clip::Copy, Clip::SelectAll] {
        app.send(Message::Clip(clip));
    }
    app.send(Message::Pasted(Some("two".into())));
    assert_eq!(app.text(), "one");
}
