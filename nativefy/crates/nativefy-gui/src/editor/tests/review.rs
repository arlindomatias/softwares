//! NAT-011: the review loop, through the widgets where it matters. Reports
//! are built by hand, or come from the real worker without any sleeping.

use std::ops::Range;

use iced::advanced::text::editor::Editor as _;
use iced::keyboard::key::{Code, Named};
use iced::widget::text_editor::Selection;
use iced::{Event, Point, Rectangle, mouse};
use nativefy_core::{Category, Confidence, Document, Finding};
use nativefy_engine::Outcome;
use nativefy_settings::{Dialect, Theme};

use nativefy_settings::{FontFamily, View};

use super::super::annotate::{Label, PADDING, rects};
use super::super::review::{PAGE, count, label};
use super::screen::Screen;
use super::*;

/// A key as the window system reports it.
pub(super) fn key(key: Key, code: Code, modifiers: Modifiers) -> Event {
    let text = match &key {
        Key::Character(c) if !modifiers.command() => Some(c.clone()),
        _ => None,
    };
    Event::Keyboard(keyboard::Event::KeyPressed {
        key: key.clone(),
        modified_key: key,
        physical_key: Physical::Code(code),
        location: keyboard::Location::Standard,
        modifiers,
        repeat: false,
        text,
    })
}

pub(super) fn f(named: Named, code: Code) -> Event {
    key(Key::Named(named), code, Modifiers::empty())
}

pub(super) fn shift(named: Named, code: Code) -> Event {
    key(Key::Named(named), code, Modifiers::SHIFT)
}

pub(super) fn ctrl(c: &str, code: Code) -> Event {
    key(Key::Character(c.into()), code, Modifiers::CTRL)
}

pub(super) fn ctrl_shift(c: &str, code: Code) -> Event {
    key(
        Key::Character(c.into()),
        code,
        Modifiers::CTRL | Modifiers::SHIFT,
    )
}

pub(super) fn f8() -> Event {
    f(Named::F8, Code::F8)
}

pub(super) fn escape() -> Event {
    f(Named::Escape, Code::Escape)
}

/// A window on an app. Each call is one event and the frames it causes.
pub(super) struct Window {
    pub(super) app: App,
    pub(super) screen: Screen,
}

impl Window {
    pub(super) fn new(app: App) -> Self {
        Self::sized(app, 1100.0, 700.0)
    }

    pub(super) fn sized(app: App, width: f32, height: f32) -> Self {
        let mut window = Self {
            app,
            screen: Screen::new(width, height),
        };
        window.draw();
        window
    }

    pub(super) fn event(&mut self, at: Option<Point>, event: Event) {
        let messages = self
            .screen
            .frame(&self.app.editor, at, &[event], &mut self.app.operations);
        for message in messages {
            self.app.send(message);
        }
        self.draw();
    }

    /// Runs waiting operations and lays everything out.
    pub(super) fn draw(&mut self) {
        let messages = self
            .screen
            .frame(&self.app.editor, None, &[], &mut self.app.operations);
        assert!(messages.is_empty());
    }

    pub(super) fn press(&mut self, event: Event) {
        self.event(None, event);
    }

    pub(super) fn click(&mut self, at: Point) {
        self.event(
            Some(at),
            Event::Mouse(mouse::Event::ButtonPressed(mouse::Button::Left)),
        );
        self.event(
            Some(at),
            Event::Mouse(mouse::Event::ButtonReleased(mouse::Button::Left)),
        );
    }

    /// Typed on the keyboard, into whatever has the focus.
    pub(super) fn keys(&mut self, typed: &str) {
        for c in typed.chars() {
            let c = c.to_string();
            self.press(key(
                Key::Character(c.as_str().into()),
                Code::KeyQ,
                Modifiers::empty(),
            ));
        }
    }

    /// The bounds of the editor in the window.
    pub(super) fn origin(&mut self) -> Rectangle {
        self.screen.bounds(&self.app.editor, EDITOR_ID)
    }

    /// The visible underlines, in window coordinates.
    pub(super) fn underlines(&mut self) -> Vec<(usize, Rectangle)> {
        // Lays the mirror out for this window size first.
        let origin = self.origin();
        let mirror = self.app.editor.session.content.mirror();
        rects(mirror.buffer(), &self.app.editor.marks(), |m| &m.range)
            .into_iter()
            .map(|(i, r)| {
                let gutter = self.app.editor.look().gutter;
                let left = origin.x + PADDING + gutter;
                let offset = iced::Vector::new(left, origin.y + PADDING);
                (i, r + offset)
            })
            .filter(|(_, r)| origin.contains(r.center()))
            .collect()
    }

    pub(super) fn active(&self) -> Option<usize> {
        self.app.editor.session.analysis.active()
    }

    pub(super) fn text(&self) -> &str {
        self.app.text()
    }

    pub(super) fn caret(&self) -> usize {
        caret(&self.app.editor.session.content)
    }
}

/// The caret as drawn, relative to the text.
fn caret_point(app: &App) -> Point {
    match app.editor.session.content.mirror().selection() {
        Selection::Caret(point) => point,
        Selection::Range(_) => panic!("a selection"),
    }
}

/// A current report with one finding per entry: text, rule and replacements.
pub(super) fn report(app: &mut App, entries: &[(&str, &str, &[&str])]) {
    let document = &app.editor.session.document;
    let mut from = 0;
    let findings: Vec<Finding> = entries
        .iter()
        .map(|&(needle, rule, replacements)| {
            let start = from + document.text()[from..].find(needle).expect(needle);
            from = start + needle.len();
            Finding {
                document: document.id(),
                revision: document.revision(),
                generation: document.generation(),
                rule: rule.into(),
                rule_version: "test".into(),
                category: if rule == "SpellCheck" {
                    Category::Mechanics
                } else {
                    Category::Agreement
                },
                confidence: Confidence::Probable,
                explanation: "Synthetic explanation.".into(),
                range: start..from,
                expected: needle.into(),
                replacements: replacements.iter().map(|&r| r.into()).collect(),
                manual_only: true,
            }
        })
        .collect();
    deliver(app, Outcome::Complete(findings));
}

/// A card click selects, a second one collapses.
pub(super) fn select(app: &mut App, index: usize) {
    if app.editor.session.analysis.active() != Some(index) {
        app.send(Message::Card(index));
    }
}

pub(super) fn deliver(app: &mut App, outcome: Outcome) {
    let document = &app.editor.session.document;
    let report = Report {
        document: document.id(),
        revision: document.revision(),
        generation: document.generation(),
        outcome,
    };
    app.send(Message::Analyzed(report));
}

pub(super) fn found(app: &App) -> Vec<&str> {
    app.editor
        .session
        .analysis
        .findings
        .iter()
        .map(|f| f.expected.as_str())
        .collect()
}

/// Starts the real worker without debounce.
pub(super) fn checked(mut app: App) -> Checked {
    app.editor.worker.set_options(&Preferences {
        analysis_delay_ms: 0,
        ..app.editor.settings.clone()
    });
    let mut checked = Checked::of(app);
    checked.settle();
    checked
}

#[test]
fn a_document_is_corrected_by_keyboard_saved_and_reopened() {
    for (name, source, fixed) in [
        (
            "a.txt",
            "\u{FEFF}We saw teh cell.\r\n\r\nIt was clear.\r\n",
            "\u{FEFF}We saw the cell.\r\n\r\nIt was clear.\r\n",
        ),
        (
            "a.md",
            "# Results\n\nWe saw **teh** cell in `teh` [log](http://teh.example).\n",
            "# Results\n\nWe saw **the** cell in `teh` [log](http://teh.example).\n",
        ),
    ] {
        let app = App::new();
        let path = app.file(name, source);
        let mut app = app;
        app.open(&path);
        let mut checked = checked(app);
        assert_eq!(checked.found(), ["teh"], "{name}");

        let mut window = Window::new(checked.app);
        window.press(f8());
        assert_eq!(window.active(), Some(0));
        assert!(window.app.editor.session.popup);
        let at = window.app.editor.session.analysis.findings[0].range.start;
        assert_eq!(window.caret(), at);
        let rank = window.app.editor.session.analysis.findings[0]
            .replacements
            .iter()
            .position(|r| r == "the")
            .unwrap();
        let digit = [
            Code::Digit1,
            Code::Digit2,
            Code::Digit3,
            Code::Digit4,
            Code::Digit5,
        ];
        window.press(ctrl(&(rank + 1).to_string(), digit[rank]));
        let corrected = fixed.trim_start_matches('\u{FEFF}');
        let original = source.trim_start_matches('\u{FEFF}');
        assert_eq!(window.text(), corrected, "{name}");
        assert!(!window.app.editor.session.popup && window.app.editor.dirty());

        // One step each way, and the focus stayed in the editor.
        window.press(ctrl("z", Code::KeyZ));
        assert_eq!(window.text(), original);
        window.press(ctrl("y", Code::KeyY));
        assert_eq!(window.text(), corrected);
        window.press(ctrl("s", Code::KeyS));
        assert_eq!(fs::read_to_string(&path).unwrap(), fixed, "{name}");

        checked.app = window.app;
        checked.settle();
        assert_eq!(checked.status(), "No issues found.");
        let (editor, _) = Editor::boot(Ok(dirs(&checked.app.folder)));
        checked.app.editor = editor;
        checked.app.open(&path);
        assert_eq!(checked.app.text(), corrected);
    }
}

#[test]
fn a_stale_protected_or_breaking_replacement_changes_nothing() {
    let entry: [(&str, &str, &[&str]); 1] = [("teh", "SpellCheck", &["the"])];
    let refused = |app: &mut App, why: &str| {
        let before = app.text().to_owned();
        app.send(Message::Accept(0));
        assert_eq!(app.text(), before, "{why}");
        assert!(
            notice(app).starts_with("Not applied"),
            "{why}: {}",
            notice(app)
        );
        app.editor.notice = None;
    };

    // An edit elsewhere keeps the finding but not the right to apply it.
    let mut app = App::new();
    app.paste("teh end");
    report(&mut app, &entry);
    app.type_in("!");
    assert_eq!(found(&app), ["teh"]);
    select(&mut app, 0);
    refused(&mut app, "stale");
    app.send(Message::TogglePause);
    refused(&mut app, "paused");
    assert!(notice(&app).is_empty());

    // Forged findings for an older revision, or other text.
    report(&mut app, &entry);
    select(&mut app, 0);
    app.editor.session.analysis.findings[0].revision = Document::new("").revision();
    refused(&mut app, "revision");
    app.editor.session.analysis.findings[0].revision = app.editor.session.document.revision();
    app.editor.session.analysis.findings[0].expected = "ten".into();
    refused(&mut app, "text");
    report(&mut app, &entry);
    select(&mut app, 0);
    app.editor.session.document.advance_generation();
    refused(&mut app, "generation");

    // Code is protected, and a replacement must not add markup.
    for (source, needle, replacement, why) in [
        (
            "Press <kbd>teh</kbd> now.\n",
            "teh",
            "the",
            "protected text",
        ),
        ("Run `teh` now.\n", "teh", "the", "Markdown structure"),
        ("We saw teh cell.\n", "teh", "*the*", "Markdown structure"),
        ("We saw teh cell.\n", "We", "# We", "Markdown structure"),
    ] {
        let mut app = App::new();
        let path = app.file("a.md", source);
        app.open(&path);
        report(&mut app, &[(needle, "SpellCheck", &[replacement])]);
        app.send(Message::Card(0));
        app.send(Message::Accept(0));
        assert_eq!(app.text(), source);
        assert!(notice(&app).contains(why), "{}", notice(&app));
        assert!(!app.editor.dirty());
    }

    // Nothing happens without a selection or under a prompt.
    let mut app = App::new();
    app.paste("teh");
    report(&mut app, &entry);
    app.send(Message::Accept(0));
    assert_eq!(app.text(), "teh");
    app.send(Message::Card(0));
    app.send(Message::New);
    app.send(Message::Accept(0));
    assert_eq!(app.text(), "teh");
    app.send(Message::Cancel);
    app.send(Message::Accept(3));
    assert_eq!(app.text(), "teh");
    app.send(Message::Accept(0));
    assert_eq!(app.text(), "the");
}

#[test]
fn an_ignored_finding_stays_ignored_and_hides_nothing_else() {
    let both: [(&str, &str, &[&str]); 2] = [
        ("teh", "SpellCheck", &["the"]),
        ("wrod", "SpellCheck", &["word"]),
    ];
    let mut app = App::new();
    app.paste("teh and wrod");
    report(&mut app, &both);
    app.send(Message::Step(true));
    app.send(Message::Ignore);
    // The caret was at the end, so the first one came first.
    assert_eq!(found(&app), ["wrod"]);
    assert_eq!(
        app.editor.session.analysis.status(),
        "1 possible issue found. 1 ignored."
    );

    // Edits elsewhere, before and after, typing next to it, undo and redo.
    let check = |app: &mut App| {
        report(app, &both);
        assert_eq!(found(app), ["wrod"], "{:?}", app.text());
    };
    app.act(Action::Move(Motion::DocumentStart));
    app.paste("Well, ");
    check(&mut app);
    app.act(Action::Move(Motion::DocumentEnd));
    app.type_in(" more");
    check(&mut app);
    app.send(Message::Undo);
    check(&mut app);
    app.send(Message::Redo);
    check(&mut app);
    app.send(Message::Dialect(Dialect::EnGb));
    assert!(found(&app).is_empty());
    check(&mut app);

    // The same place with another rule or other replacements is shown.
    report(&mut app, &[("teh", "AnA", &["the"])]);
    assert_eq!(found(&app), ["teh"]);
    report(&mut app, &[("teh", "SpellCheck", &["tea"])]);
    assert_eq!(found(&app), ["teh"]);
    // So is the same word elsewhere.
    app.paste(" teh");
    report(
        &mut app,
        &[
            ("teh", "SpellCheck", &["the"]),
            ("teh", "SpellCheck", &["the"]),
        ],
    );
    assert_eq!(app.editor.session.analysis.findings.len(), 1);
    assert!(app.editor.session.analysis.findings[0].range.start > 10);

    // Changing the ignored word forgets the ignore.
    let mut app = App::new();
    app.paste("teh and wrod");
    report(&mut app, &both);
    app.send(Message::Card(0));
    app.send(Message::Ignore);
    app.act(Action::Move(Motion::DocumentStart));
    for _ in 0..3 {
        app.act(Action::Move(Motion::Right));
    }
    app.type_in("n");
    app.send(Message::Undo);
    report(&mut app, &both);
    assert_eq!(found(&app), ["teh", "wrod"]);

    // A new document ignores nothing.
    app.send(Message::Card(0));
    app.send(Message::Ignore);
    app.send(Message::New);
    app.send(Message::Discard);
    app.paste("teh and wrod");
    report(&mut app, &both);
    assert_eq!(found(&app), ["teh", "wrod"]);
}

#[test]
fn a_word_is_added_listed_and_removed() {
    let mut app = App::new();
    app.paste("The zorbex gene and the plasmid assay.");
    let mut checked = checked(app);
    assert_eq!(checked.found(), ["zorbex", "plasmid"]);
    let generation = checked.app.editor.session.document.generation();
    let mut window = Window::new(checked.app);
    window.press(ctrl("k", Code::KeyK));
    assert!(notice(&window.app).contains("Only a spelling issue"));
    assert!(!window.app.path("data").exists(), "no dictionary yet");

    window.app.act(Action::Move(Motion::DocumentStart));
    window.press(f8());
    window.press(ctrl("k", Code::KeyK));
    // Old findings vanish at once and the text is checked again.
    assert!(window.app.editor.session.document.generation() > generation);
    assert!(found(&window.app).is_empty());
    assert_eq!(window.app.editor.session.analysis.status(), "Checking…");
    checked.app = window.app;
    checked.settle();
    assert_eq!(checked.found(), ["plasmid"]);

    // It survives a restart.
    let (editor, _) = Editor::boot(Ok(dirs(&checked.app.folder)));
    assert_eq!(*editor.worker.config().terms, ["zorbex".to_owned()]);

    let mut window = Window::new(checked.app);
    // Term keys do nothing while the dictionary is hidden.
    window.press(ctrl_shift("K", Code::KeyK));
    assert_eq!(window.app.editor.worker.config().terms.len(), 1);
    window.press(ctrl(",", Code::Comma));
    window.press(ctrl_shift("K", Code::KeyK));
    assert_eq!(window.app.editor.worker.config().terms.len(), 1);
    window.press(f(Named::F4, Code::F4));
    window.press(f(Named::F4, Code::F4));
    window.press(f(Named::F2, Code::F2));
    window.press(ctrl_shift("K", Code::KeyK));
    assert!(window.app.editor.worker.config().terms.is_empty());
    checked.app = window.app;
    checked.settle();
    assert_eq!(checked.found(), ["zorbex", "plasmid"]);
}

#[test]
fn switching_the_dialect_drops_old_findings() {
    let mut app = App::new();
    app.paste("The colour is clear.");
    let mut checked = checked(app);
    assert_eq!(checked.found(), ["colour"]);
    checked.app.send(Message::Card(0));
    checked.app.send(Message::Dialect(Dialect::EnGb));
    assert!(found(&checked.app).is_empty());
    assert_eq!(checked.status(), "Checking…");
    checked.app.send(Message::Accept(0));
    assert_eq!(checked.app.text(), "The colour is clear.");
    checked.settle();
    assert_eq!(checked.status(), "No issues found.");
    checked.app.send(Message::Dialect(Dialect::EnUs));
    checked.settle();
    assert_eq!(checked.found(), ["colour"]);
    assert_eq!(
        label(&checked.app.editor.session.analysis.findings[0]),
        Label::Consistency
    );
}

/// Wrapping, emoji, combining accents and all kinds of line endings.
const MIXED: &str = concat!(
    "The results indicates a change in the measured response, and this long paragraph ",
    "keeps running so that it wraps several times in a narrow window before the data was ",
    "shows to be consistent across every repeated measurement of the cohort.\r\n",
    "Family 👨‍👩‍👧‍👦 and flag 🇧🇷 come before teh typo, then a cafe\u{301} naive\u{308}ty check.\n",
    "\r",
    "A classic Mac line has an error here.\r",
    "\n\rThe final line uses 👩🏽‍🔬 an researcher and has no line ending",
);

const NEEDLES: [&str; 8] = [
    "indicates",
    "data was shows to be consistent",
    "👨‍👩‍👧‍👦",
    "teh",
    "cafe\u{301}",
    "naive\u{308}ty",
    "an error",
    "an researcher",
];

fn mixed(width: f32, height: f32, repeat: usize) -> Window {
    let app = App::new();
    let path = app.file("a.txt", &format!("{MIXED}\n").repeat(repeat));
    let mut app = app;
    app.open(&path);
    let entries: Vec<(&str, &str, &[&str])> = (0..repeat)
        .flat_map(|_| NEEDLES.map(|needle| (needle, "AnA", &["x"][..])))
        .collect();
    report(&mut app, &entries);
    Window::sized(app, width, height)
}

#[test]
fn clicks_and_keys_reach_the_same_finding() {
    let mut wrapped = 0;
    // The narrow window is tall, so that a wrapped finding shows whole.
    for (width, height) in [(500.0, 900.0), (760.0, 420.0), (1280.0, 420.0)] {
        // Short enough that later findings need scrolling.
        let mut window = mixed(width, height, 2);
        let count = window.app.editor.session.analysis.findings.len();
        window.app.act(Action::Move(Motion::DocumentStart));
        window.draw();
        for index in 0..count {
            window.press(f8());
            assert_eq!(window.active(), Some(index), "{width}");
            let range = window.app.editor.session.analysis.findings[index]
                .range
                .clone();
            assert_eq!(window.caret(), range.start);
            window.press(escape());
            assert!(!window.app.editor.session.popup);

            let own: Vec<Rectangle> = window
                .underlines()
                .into_iter()
                .filter(|&(i, _)| i == index)
                .map(|(_, r)| r)
                .collect();
            assert!(!own.is_empty(), "finding {index} hidden at {width}");
            let lines = rects(
                window.app.editor.session.content.mirror().buffer(),
                &window.app.editor.marks(),
                |m| &m.range,
            );
            wrapped += usize::from(lines.iter().filter(|&&(i, _)| i == index).count() > 1);
            for rect in own {
                for x in [rect.x + 1.0, rect.center_x(), rect.x + rect.width - 1.0] {
                    window.app.send(Message::Card(index));
                    assert_eq!(window.active(), None);
                    window.draw();
                    window.click(Point::new(x, rect.center_y()));
                    assert_eq!(window.active(), Some(index), "{width} {x} {rect:?}");
                    assert!(window.app.editor.session.popup);
                    // The stock editor agrees with where the underline is.
                    let at = window.caret();
                    assert!(
                        (range.start..=range.end).contains(&at),
                        "caret {at} outside {range:?} at {width}"
                    );
                    window.press(escape());
                }
            }
        }
        // Shift+F8 goes back.
        window.press(shift(Named::F8, Code::F8));
        assert_eq!(window.active(), Some(count - 2));
    }
    assert!(wrapped > 0, "no finding wrapped");
}

/// Clicks a grid in the stock editor and asks the mirror about each point.
#[test]
fn the_mirror_has_the_layout_and_scroll_of_the_editor() {
    let plain = View::default();
    let looks = [
        plain,
        View {
            font: FontFamily::Serif,
            font_size: 24,
            line_spacing: 200,
            ..plain
        },
        View {
            font: FontFamily::Mono,
            font_size: 12,
            line_spacing: 100,
            break_words: true,
            line_numbers: true,
            ..plain
        },
        View {
            line_numbers: true,
            ..plain
        },
    ];
    for look in looks {
        mirrored(look);
    }
}

fn mirrored(look: View) {
    let mut window = mixed(700.0, 400.0, 4);
    window.app.editor.settings.view = look;
    let same = |window: &mut Window, when: &str| {
        window.draw();
        let area = window.origin().size();
        let lines = |content: &Buffer| -> Vec<(String, String)> {
            content
                .lines()
                .map(|l| (l.text.into_owned(), l.ending.as_str().to_owned()))
                .collect()
        };
        let mirrored: Vec<(String, String)> = window
            .app
            .editor
            .session
            .content
            .mirror()
            .buffer()
            .lines
            .iter()
            .map(|l| (l.text().to_owned(), l.ending().as_str().to_owned()))
            .collect();
        assert_eq!(
            lines(&window.app.editor.session.content),
            mirrored,
            "{when}"
        );
        let mut y = 1.0;
        while y < area.height - 2.0 * PADDING {
            let mut x = 0.0;
            while x < area.width - 2.0 * PADDING - window.app.editor.look().gutter {
                let hit = window
                    .app
                    .editor
                    .session
                    .content
                    .mirror()
                    .buffer()
                    .hit(x, y)
                    .unwrap();
                window
                    .app
                    .editor
                    .session
                    .content
                    .perform(Action::Click(Point::new(x, y)));
                let at = window.app.editor.session.content.cursor().position;
                assert_eq!(
                    (at.line, at.column),
                    (hit.line, hit.index),
                    "{when} {x},{y}"
                );
                x += 31.0;
            }
            y += 17.0;
        }
    };
    same(&mut window, "start");
    window.app.act(Action::Scroll { lines: 9 });
    same(&mut window, "scrolled");
    window.app.act(Action::Move(Motion::DocumentEnd));
    same(&mut window, "end");
    window.app.paste(&format!("\n{}\n", "longword".repeat(60)));
    same(&mut window, "long word");
    window.app.paste("\nMore text.\r\n\r\nAnd more.");
    same(&mut window, "pasted");
    window.app.act(Action::Move(Motion::DocumentStart));
    window.app.act(Action::Select(Motion::Down));
    window.app.act(Action::Edit(Edit::Delete));
    same(&mut window, "deleted");
    window.app.send(Message::Undo);
    same(&mut window, "undone");
    window.screen.size.width = 480.0;
    same(&mut window, "narrow");
}

#[test]
fn the_mirror_shapes_only_what_it_shows() {
    let mut app = App::new();
    app.paste(&"teh word\n\n".repeat(200));
    let path = app.file("long.txt", app.text());
    let mut app = App::new();
    app.open(&path);
    let window = Window::new(app);
    let mirror = window.app.editor.session.content.mirror();
    let shaped = mirror
        .buffer()
        .lines
        .iter()
        .filter(|line| line.shape_opt().is_some())
        .count();
    assert!((1..100).contains(&shaped), "{shaped} of 400 lines");
}

#[test]
fn underlines_follow_edits_scrolling_and_undo() {
    let mut window = mixed(900.0, 500.0, 2);
    window.app.act(Action::Move(Motion::DocumentStart));
    window.draw();
    // The second finding stays in view when the text scrolls a line.
    let at = |window: &mut Window| window.underlines().iter().find(|u| u.0 == 1).unwrap().1;
    let first = at(&mut window);
    window.app.paste("New line.\n");
    window.draw();
    assert!(at(&mut window).y > first.y);
    window.app.send(Message::Undo);
    report_again(&mut window.app);
    window.draw();
    assert_eq!(at(&mut window), first);
    window.app.act(Action::Scroll { lines: 1 });
    window.draw();
    assert!(at(&mut window).y < first.y);
}

fn report_again(app: &mut App) {
    let entries: Vec<(&str, &str, &[&str])> = (0..2)
        .flat_map(|_| NEEDLES.map(|needle| (needle, "AnA", &["x"][..])))
        .collect();
    report(app, &entries);
}

#[test]
fn typing_at_the_bottom_keeps_the_caret_in_view() {
    let app = App::new();
    let path = app.file("a.txt", &"A line of text.\n".repeat(200));
    let mut app = app;
    app.open(&path);
    let mut window = Window::sized(app, 900.0, 500.0);
    let text_height = window.origin().height - 2.0 * PADDING;
    let center = window.origin().center();
    window.click(center);
    window.press(key(Key::Named(Named::End), Code::End, Modifiers::CTRL));
    for _ in 0..5 {
        window.keys("more");
        window.press(f(Named::Enter, Code::Enter));
        let caret = caret_point(&window.app);
        assert!(caret.y >= 0.0 && caret.y < text_height, "{caret:?}");
    }
    assert!(window.text().ends_with("more\n"));
    // The stock editor shows the same place.
    let caret = caret_point(&window.app);
    let before = window.caret();
    let origin = window.origin().position();
    window.click(origin + iced::Vector::new(PADDING + caret.x, PADDING + caret.y + 4.0));
    assert_eq!(window.caret(), before);
}

#[test]
fn typing_focus_and_caret_survive_reports_notices_and_panels() {
    let mut window = Window::new(App::new());
    window.keys("teh end");
    report(&mut window.app, &[("teh", "SpellCheck", &["the"])]);
    window.draw();
    window.keys(" x");
    assert_eq!(window.text(), "teh end x");
    deliver(&mut window.app, Outcome::Failed);
    window.draw();
    assert_eq!(
        window.app.editor.session.analysis.status(),
        "Checking failed. Check all tries again."
    );
    window.app.editor.notice = Some("A notice.".into());
    window.keys("y");
    window.press(f(Named::F9, Code::F9));
    window.keys("z");
    window.press(ctrl(",", Code::Comma));
    window.keys("!");
    // Escape closes the panel and keeps the focus.
    window.press(escape());
    window.press(escape());
    window.keys("?");
    assert_eq!(window.text(), "teh end xyz!?");
}

#[test]
fn every_review_action_has_a_key_that_works_with_or_without_focus() {
    for focused in [true, false] {
        let mut app = App::new();
        app.paste("teh and wrod and agin");
        report(
            &mut app,
            &[
                ("teh", "SpellCheck", &["the", "tea", "ten", "eh", "Te"]),
                ("wrod", "SpellCheck", &["word"]),
                ("agin", "SpellCheck", &["again"]),
            ],
        );
        app.act(Action::Move(Motion::DocumentStart));
        if !focused {
            app.operations.clear();
        }
        let mut window = Window::new(app);
        window.press(f8());
        window.press(f8());
        window.press(shift(Named::F8, Code::F8));
        assert_eq!(window.active(), Some(0), "{focused}");
        window.press(escape());
        assert!(!window.app.editor.session.popup && window.active() == Some(0));
        window.press(escape());
        assert_eq!(window.active(), None);
        if focused {
            // Escape leaves the focus in the editor.
            window.keys("q");
            assert!(window.text().contains('q'));
            window.press(ctrl("z", Code::KeyZ));
            report(
                &mut window.app,
                &[
                    ("teh", "SpellCheck", &["the", "tea", "ten", "eh", "Te"]),
                    ("wrod", "SpellCheck", &["word"]),
                    ("agin", "SpellCheck", &["again"]),
                ],
            );
        }
        window.press(f8());
        window.press(ctrl("5", Code::Digit5));
        assert!(window.text().starts_with("Te and"), "{}", window.text());
        window.press(ctrl("z", Code::KeyZ));
        report(
            &mut window.app,
            &[
                ("wrod", "SpellCheck", &["word"]),
                ("agin", "SpellCheck", &["again"]),
            ],
        );
        window.press(f8());
        window.press(ctrl("i", Code::KeyI));
        assert_eq!(found(&window.app), ["agin"]);
        window.press(f8());
        window.press(ctrl("k", Code::KeyK));
        assert_eq!(
            *window.app.editor.worker.config().terms,
            ["agin".to_owned()]
        );

        window.press(f(Named::F9, Code::F9));
        assert_eq!(window.app.editor.side, Side::Hidden);
        window.press(f(Named::F9, Code::F9));
        assert_eq!(window.app.editor.side, Side::Review);

        // Settings keys act only while the settings are shown.
        let before = window.app.editor.settings.clone();
        for event in [
            ctrl("t", Code::KeyT),
            ctrl("e", Code::KeyE),
            ctrl("l", Code::KeyL),
            ctrl_shift("O", Code::KeyO),
        ] {
            window.press(event);
        }
        assert_eq!(window.app.editor.settings, before);
        window.press(ctrl(",", Code::Comma));
        window.press(ctrl("t", Code::KeyT));
        window.press(ctrl("e", Code::KeyE));
        window.press(ctrl("l", Code::KeyL));
        window.press(ctrl_shift("O", Code::KeyO));
        let settings = &window.app.editor.settings;
        assert_eq!(settings.theme, Theme::Light);
        assert_eq!(settings.dialect, Dialect::EnGb);
        assert_eq!(settings.analysis_delay_ms, 800);
        assert!(settings.reopen_last_file);
        window.press(f(Named::F4, Code::F4));
        window.press(f(Named::F4, Code::F4));
        window.press(f(Named::F2, Code::F2));
        window.press(shift(Named::F2, Code::F2));
        window.press(ctrl_shift("K", Code::KeyK));
        assert!(window.app.editor.worker.config().terms.is_empty());
        window.press(escape());
        assert_eq!(window.app.editor.side, Side::Review);
    }
}

#[test]
fn themes_and_settings_persist() {
    let mut app = App::new();
    assert_eq!(app.editor.theme(), None);
    app.send(Message::Theme(Theme::Dark));
    assert_eq!(app.editor.theme(), Some(iced::Theme::Dark));
    app.send(Message::Theme(Theme::Light));
    app.send(Message::Dialect(Dialect::EnGb));
    app.send(Message::Delay(1500));
    app.send(Message::ToggleSettings);
    app.send(Message::ToggleReopen);
    let path = app.path("a.txt");
    app.type_in("x");
    app.send(Message::Save);
    app.send(Message::SavePicked(Some(path.clone())));

    let (editor, task) = Editor::boot(Ok(dirs(&app.folder)));
    app.editor = editor;
    app.run(task);
    let settings = &app.editor.settings;
    assert_eq!(app.editor.theme(), Some(iced::Theme::Light));
    assert_eq!(settings.dialect, Dialect::EnGb);
    assert_eq!(settings.analysis_delay_ms, 1500);
    assert_eq!(
        app.editor.worker.config().dialect,
        nativefy_engine::Dialect::British
    );
    assert_eq!(app.text(), "x");
}

#[test]
fn a_default_launch_and_review_write_nothing() {
    let mut app = App::new();
    app.paste("teh");
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    let mut window = Window::new(app);
    for event in [
        f8(),
        ctrl("1", Code::Digit1),
        ctrl(",", Code::Comma),
        f(Named::F2, Code::F2),
        ctrl_shift("K", Code::KeyK),
        escape(),
    ] {
        window.press(event);
    }
    assert_eq!(window.text(), "the");
    let folder = window.app.folder.path();
    assert!(fs::read_dir(folder).unwrap().next().is_none());
}

#[test]
fn counts_cover_prose_only() {
    assert_eq!(count("", Kind::Text), (0, 0));
    assert_eq!(count("One, two - 3.\r\n", Kind::Text), (3, 13));
    assert_eq!(count("e\u{301}t\u{e9} d'un", Kind::Text), (2, 9));
    let source = "# Title\n\nSee `code here` and **bo**ld [text](http://a.example/b).\n";
    assert_eq!(count(source, Kind::Markdown).0, 5);

    let mut app = App::new();
    assert_eq!(
        app.editor.counts_line(),
        "0 words · 0 characters · 0 issues so far · English (US) · Local analysis"
    );
    app.paste("teh word");
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    assert_eq!(
        app.editor.counts_line(),
        "2 words · 8 characters · 1 issue · English (US) · Local analysis"
    );

    // Markdown counts on open, then again when the report lands.
    let mut app = App::new();
    let path = app.file("a.md", "**one** two");
    app.open(&path);
    assert!(app.editor.counts_line().starts_with("2 words"));
    app.type_in("three ");
    assert!(app.editor.counts_line().starts_with("2 words"));
    report(&mut app, &[]);
    assert!(app.editor.counts_line().starts_with("3 words"));
}

#[test]
fn a_long_list_is_paged_and_every_finding_is_reachable() {
    let mut app = App::new();
    app.paste(&"teh ".repeat(PAGE * 2 + 5));
    let entries = vec![("teh", "SpellCheck", &["the"][..]); PAGE * 2 + 5];
    report(&mut app, &entries);
    let mut window = Window::new(app);
    window.app.act(Action::Move(Motion::DocumentStart));
    for index in 0..PAGE + 2 {
        window.press(f8());
        assert_eq!(window.active(), Some(index));
    }
    window.press(shift(Named::F8, Code::F8));
    assert_eq!(window.active(), Some(PAGE));
    // The popup buttons work with the mouse too.
    let mut ui = iced_test::Simulator::with_size(
        iced::Settings::default(),
        window.screen.size,
        window.app.editor.view(),
    );
    ui.click("Close (Esc)").unwrap();
    assert!(ui.into_messages().any(|m| matches!(m, Message::Dismiss)));
}

/// Without this the second screen buffer keeps the old theme and flickers.
#[test]
fn a_theme_change_repaints_the_whole_window() {
    let mut window = Window::new(App::new());
    for (theme, shown) in [
        (Theme::Light, iced::Theme::Light),
        (Theme::Dark, iced::Theme::Dark),
    ] {
        window.app.send(Message::Theme(theme));
        let editor = &window.app.editor;
        window.screen.frame(editor, None, &[], &mut Vec::new());
        let (page, color) = window.screen.backdrop();
        assert_eq!(page.bounds, Rectangle::with_size(window.screen.size));
        assert_eq!(color, shown.palette().background.into());
    }
}

/// Iced repaints a text without its soft edge, which then stays behind.
#[test]
fn a_changed_text_repaints_the_whole_window() {
    let mut window = Window::new(App::new());
    let page = |window: &mut Window| {
        window.draw();
        let (page, _) = window.screen.backdrop();
        assert_eq!(page.bounds, Rectangle::with_size(window.screen.size));
        assert_eq!(page.border.width, 0.0);
        page
    };
    let empty = page(&mut window);
    assert_eq!(page(&mut window), empty);
    window.app.editor.notice = Some("Saved.".into());
    let saved = page(&mut window);
    assert_ne!(saved, empty);
    window.app.editor.notice = Some("Already up to date.".into());
    assert_ne!(page(&mut window), saved);
    window.app.editor.notice = None;
    assert_eq!(page(&mut window), empty);
    window.app.type_in("x");
    assert_ne!(page(&mut window), empty);
}

/// Many random rounds of accept, undo, redo, typing, ignore, save and reopen.
#[test]
fn long_review_cycles_lose_nothing() {
    let parts = [
        "We saw teh cell. ",
        "It is an protein, and e\u{301}lan 🧬 recieve it. ",
        "A “quoted” wrod here.",
        "\n",
        "\r\n",
        "\r\n\r\n",
        "`teh` and [log](http://teh.example) teh ",
        "# Teh title\n",
    ];
    let rounds = |seed: u64| {
        let mut state = seed;
        let mut random = move |below: usize| {
            // SplitMix64.
            state = state.wrapping_add(0x9E37_79B9_7F4A_7C15);
            let z = (state ^ (state >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            let z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
            ((z ^ (z >> 31)) % below as u64) as usize
        };
        let mark = ["", "\u{FEFF}"][random(2)];
        let source: String = (0..12).map(|_| parts[random(parts.len())]).collect();
        let mut app = App::new();
        let path = app.file(["a.txt", "a.md"][random(2)], &format!("{mark}{source}"));
        app.send(Message::Delay(0));
        app.send(Message::DraftFrom("teh".into()));
        app.send(Message::DraftTo("the".into()));
        app.send(Message::AddSubstitution);
        app.send(Message::ToggleAutocorrect);
        app.open(&path);
        let mut checked = checked(app);
        let mut opened = source;
        let (mut accepted, mut ignored) = (0, false);
        for _ in 0..40 {
            checked.settle();
            checked.found();
            let before = checked.app.text().to_owned();
            let count = checked.app.editor.session.analysis.findings.len();
            match random(12) {
                0..=4 if count > 0 => {
                    let index = random(count);
                    let finding = checked.app.editor.session.analysis.findings[index].clone();
                    checked.app.send(Message::Show(index));
                    checked.app.send(Message::Accept(0));
                    let Some(new) = finding.replacements.first() else {
                        assert_eq!(checked.app.text(), before);
                        continue;
                    };
                    if checked.app.text() == before {
                        assert!(notice(&checked.app).starts_with("Not applied"));
                        continue;
                    }
                    let mut after = before.clone();
                    after.replace_range(finding.range, new);
                    assert_eq!(checked.app.text(), after, "seed {seed}");
                    checked.app.send(Message::Undo);
                    assert_eq!(checked.app.text(), before, "seed {seed}");
                    checked.app.send(Message::Redo);
                    assert_eq!(checked.app.text(), after, "seed {seed}");
                    accepted += 1;
                }
                5 => {
                    checked.app.act(Action::Move(
                        [
                            Motion::DocumentStart,
                            Motion::DocumentEnd,
                            Motion::WordRight,
                        ][random(3)],
                    ));
                    checked.app.paste(parts[random(parts.len())]);
                }
                6 => checked.app.send(Message::Undo),
                7 => checked.app.send(Message::Redo),
                8 if count > 0 && random(3) == 0 => {
                    checked.app.send(Message::Show(random(count)));
                    checked
                        .app
                        .send([Message::Ignore, Message::IgnoreAll][random(2)].clone());
                    ignored = true;
                }
                10 => {
                    checked.app.send(Message::FixAll);
                    if checked.app.editor.session.previewing() {
                        checked.app.send(Message::FixAll);
                        let after = checked.app.text().to_owned();
                        assert_ne!(after, before, "seed {seed}");
                        checked.app.send(Message::Undo);
                        assert_eq!(checked.app.text(), before, "seed {seed}");
                        checked.app.send(Message::Redo);
                        assert_eq!(checked.app.text(), after, "seed {seed}");
                    }
                }
                11 => checked.app.type_in([" teh ", "teh, ", "x "][random(3)]),
                _ => {
                    checked.app.send(Message::Save);
                    assert!(!checked.app.editor.dirty(), "{}", notice(&checked.app));
                    assert_eq!(read(&path), format!("{mark}{before}"), "seed {seed}");
                    if random(2) == 0 {
                        continue;
                    }
                    let known = findings(&checked);
                    let (editor, _) = Editor::boot(Ok(dirs(&checked.app.folder)));
                    checked.app.editor = editor;
                    checked = Checked::of(checked.app);
                    checked.app.open(&path);
                    checked.settle();
                    assert_eq!(checked.app.text(), before, "seed {seed}");
                    if !ignored {
                        assert_eq!(findings(&checked), known, "seed {seed}");
                    }
                    (opened, ignored) = (before, false);
                }
            }
        }
        loop {
            let revision = checked.app.editor.session.document.revision();
            checked.app.send(Message::Undo);
            if checked.app.editor.session.document.revision() == revision {
                break;
            }
        }
        assert_eq!(checked.app.text(), opened, "seed {seed}");
        accepted
    };
    let accepted: usize = std::thread::scope(|scope| {
        let threads: Vec<_> = (0..4)
            .map(|t| scope.spawn(move || (0..3).map(|i| rounds(t * 100 + i)).sum::<usize>()))
            .collect();
        threads.into_iter().map(|t| t.join().unwrap()).sum()
    });
    assert!(accepted > 50, "{accepted}");
}

/// What a check found, without the numbers of one session.
fn findings(checked: &Checked) -> Vec<(Range<usize>, String, Vec<String>)> {
    let findings = &checked.app.editor.session.analysis.findings;
    findings
        .iter()
        .map(|f| (f.range.clone(), f.rule.clone(), f.replacements.clone()))
        .collect()
}
