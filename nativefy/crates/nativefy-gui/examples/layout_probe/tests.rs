//! Headless tests with `iced_test`. Positions are logical pixels.
use iced::advanced::graphics::text::Paragraph;
use iced::advanced::text::{self, Paragraph as _};
use iced::widget::text_editor::{Action, Content, Position};
use iced::{Event, Point, Rectangle, Settings, Size, Vector, keyboard};
use iced_test::simulator::{Simulator, click};

use crate::annotated::{PADDING, Review, TEXT_SIZE, range_rects};
use crate::{Message, Probe, offset, position, sample};

/// Outer padding of the probe view.
const MARGIN: f32 = 12.0;

/// Scrollable width for narrow windows and a 1280 px window at four scales.
const WIDTHS: [f32; 7] = [320.0, 420.0, 640.0, 853.0, 1024.0, 1280.0 / 1.25, 1280.0];
const HEIGHT: f32 = 1600.0;

fn probe() -> Probe {
    Probe::new(sample::SOURCE, sample::findings())
}

/// Runs events against a fresh view and applies the resulting messages.
fn send(probe: &mut Probe, width: f32, at: Option<Point>, events: Vec<Event>) -> Vec<Message> {
    let mut ui = Simulator::with_size(Settings::default(), Size::new(width, HEIGHT), probe.view());

    if let Some(point) = at {
        ui.point_at(point);
    }

    let _ = ui.simulate(events);
    let messages: Vec<Message> = ui.into_messages().collect();

    for message in messages.clone() {
        let _ = probe.update(message);
    }

    messages
}

fn key(named: keyboard::key::Named, modifiers: keyboard::Modifiers) -> Event {
    Event::Keyboard(keyboard::Event::KeyPressed {
        key: keyboard::Key::Named(named),
        modified_key: keyboard::Key::Named(named),
        physical_key: keyboard::key::Physical::Unidentified(
            keyboard::key::NativeCode::Unidentified,
        ),
        location: keyboard::Location::Standard,
        modifiers,
        text: None,
        repeat: false,
    })
}

fn f8() -> Event {
    key(keyboard::key::Named::F8, keyboard::Modifiers::default())
}

/// The layout the widget builds for a window of this width.
fn shadow(source: &str, width: f32) -> Paragraph {
    let renderer_font = Settings::default().default_font;
    let font = if renderer_font == iced::Font::DEFAULT {
        // The simulator replaces the default font with this one.
        iced::Font::with_name("Fira Sans")
    } else {
        renderer_font
    };

    Paragraph::with_text(text::Text {
        content: source,
        bounds: Size::new(width - 2.0 * MARGIN - 2.0 * PADDING, f32::INFINITY),
        size: TEXT_SIZE.into(),
        line_height: text::LineHeight::default(),
        font,
        align_x: text::Alignment::Default,
        align_y: iced::alignment::Vertical::Top,
        shaping: text::Shaping::Advanced,
        wrapping: text::Wrapping::Word,
    })
}

/// Window position of a rectangle from the shadow layout.
fn on_screen(rect: Rectangle) -> Rectangle {
    rect + Vector::new(MARGIN + PADDING, MARGIN + PADDING)
}

fn caret(probe: &Probe) -> usize {
    offset(&probe.content, probe.content.cursor().position)
}

#[test]
fn content_keeps_mixed_line_endings_and_offsets() {
    for source in [
        sample::SOURCE,
        "a\r\nb\nc\rd\n\re",
        "a\n",
        "a\r\n\r\n",
        "",
        "a\n\r\nb",
    ] {
        let content = Content::<iced::Renderer>::with_text(source);
        assert_eq!(content.text(), source);

        for (index, _) in source.char_indices() {
            let place: Position = position(&content, index);
            // The second byte of a line ending has no editor position.
            if !source[..index].ends_with(['\r', '\n'])
                || !source[index..].starts_with(['\r', '\n'])
            {
                assert_eq!(offset(&content, place), index, "{source:?}");
            }
        }
    }
}

#[test]
fn click_and_keyboard_locate_the_same_range() {
    let findings = sample::findings();
    let mut wrapped = 0;

    for width in WIDTHS {
        let layout = shadow(sample::SOURCE, width);
        let mut keys = probe();

        for (index, range) in findings.iter().enumerate() {
            send(&mut keys, width, None, vec![f8()]);
            assert_eq!(keys.active, Some(index));
            assert_eq!(caret(&keys), range.start);

            let rects = range_rects(&layout, range);
            assert!(!rects.is_empty(), "finding {index} at {width}");
            wrapped += usize::from(rects.len() > 1);

            for rect in rects.into_iter().map(on_screen) {
                // Ends and middle of the underline.
                for x in [rect.x + 1.0, rect.center_x(), rect.x + rect.width - 1.0] {
                    let mut mouse = probe();
                    let point = Point::new(x, rect.center_y());
                    send(&mut mouse, width, Some(point), click().collect());

                    assert_eq!(mouse.active, keys.active, "{index} at {width} {point:?}");
                    assert!(mouse.popup.is_some());
                    // The stock editor's own hit test agrees with the underline.
                    let at = caret(&mouse);
                    assert!(
                        (range.start..=range.end).contains(&at),
                        "caret {at} outside {range:?} at {width}"
                    );
                }
            }
        }
    }

    assert!(wrapped > 0, "no finding wrapped");
}

/// Clicks a grid over the whole text in the stock editor and in the shadow layout.
#[test]
fn shadow_layout_matches_the_stock_editor() {
    for width in WIDTHS {
        let mut probe = probe();
        // Lay out the shared editor without touching it.
        let _ = Simulator::with_size(Settings::default(), Size::new(width, HEIGHT), probe.view());
        let layout = shadow(sample::SOURCE, width);
        let mut y = 1.0;

        while y < layout.min_bounds().height {
            let mut x = 0.0;

            while x < layout.bounds().width {
                probe.content.perform(Action::Click(Point::new(x, y)));
                let hit = layout.buffer().hit(x, y).expect("hit");
                let editor = probe.content.cursor().position;

                assert_eq!(
                    (editor.line, editor.column),
                    (hit.line, hit.index),
                    "point {x},{y} at {width}"
                );
                x += 3.0;
            }

            y += 7.0;
        }
    }
}

#[test]
fn keys_cycle_dismiss_and_popup_blocks_clicks() {
    let findings = sample::findings();
    let mut probe = probe();
    let shift = keyboard::Modifiers::SHIFT;

    send(
        &mut probe,
        640.0,
        None,
        vec![key(keyboard::key::Named::F8, shift)],
    );
    assert_eq!(probe.active, Some(findings.len() - 1));
    send(&mut probe, 640.0, None, vec![f8()]);
    assert_eq!(probe.active, Some(0));

    // A click inside the popup never reaches the text below it.
    let anchor = probe.popup.expect("popup");
    let inside = anchor + Vector::new(MARGIN + 100.0, MARGIN + 20.0);
    let messages = send(&mut probe, 640.0, Some(inside), click().collect());
    assert!(messages.is_empty(), "{messages:?}");

    // The popup button is clickable.
    let mut ui = Simulator::with_size(Settings::default(), Size::new(640.0, HEIGHT), probe.view());
    ui.click("Close").expect("close button");
    assert!(
        ui.into_messages()
            .any(|m| matches!(m, Message::Review(Review::Dismiss)))
    );

    let escape = key(keyboard::key::Named::Escape, keyboard::Modifiers::default());
    send(&mut probe, 640.0, None, vec![escape]);
    assert!(probe.popup.is_none());
}

/// Iced's handling of input method events. No real input method runs here.
#[test]
fn input_method_commit_edits_and_drops_stale_findings() {
    let mut probe = probe();
    let layout = shadow(sample::SOURCE, 640.0);
    let range = sample::findings()[0].clone();
    let rect = on_screen(range_rects(&layout, &range)[0]);
    let mut events: Vec<Event> = click().collect();
    events.push(Event::InputMethod(
        iced::advanced::input_method::Event::Commit("é".to_owned()),
    ));

    send(
        &mut probe,
        640.0,
        Some(Point::new(rect.x + 1.0, rect.center_y())),
        events,
    );

    let mut expected = sample::SOURCE.to_owned();
    expected.insert(range.start, 'é');
    assert_eq!(probe.content.text(), expected);
    assert!(probe.findings.is_empty());
    assert!(probe.popup.is_none());
}
