//! NAT-003 prototype. Not part of the shipped binary.
//!
//! `cargo run -p nativefy-gui --example layout_probe [-- OPTIONS]`
//!
//! F8 and Shift+F8 move between findings. Escape closes the popup.
//! Options: `--fullscreen` and `--log`, which prints review events and caret positions.
mod annotated;
mod sample;
#[cfg(test)]
mod tests;

use std::ops::Range;

use iced::widget::operation::{AbsoluteOffset, scroll_to};
use iced::widget::{Space, button, column, container, opaque, pin, row, scrollable, stack};
use iced::widget::{text, text_editor};
use iced::{Element, Point, Shrink, Task, window};

use annotated::{Annotated, PADDING, POPUP_WIDTH, Review, TEXT_SIZE};

const SCROLL: &str = "editor-scroll";

fn main() -> iced::Result {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let fullscreen = args.iter().any(|a| a == "--fullscreen");
    let log = args.iter().any(|a| a == "--log");
    iced::application(
        move || {
            let mut probe = Probe::new(sample::SOURCE, sample::findings());
            probe.log = log;
            probe
        },
        Probe::update,
        Probe::view,
    )
    .title("Nativefy layout probe")
    .window(window::Settings {
        fullscreen,
        ..window::Settings::default()
    })
    .run()
}

struct Probe {
    content: text_editor::Content,
    findings: Vec<Range<usize>>,
    active: Option<usize>,
    popup: Option<Point>,
    log: bool,
}

#[derive(Debug, Clone)]
enum Message {
    Edit(text_editor::Action),
    Review(Review),
}

/// Byte offset in the source for an editor position.
fn offset(content: &text_editor::Content, position: text_editor::Position) -> usize {
    content
        .lines()
        .take(position.line)
        .map(|line| line.text.len() + line.ending.as_str().len())
        .sum::<usize>()
        + position.column
}

/// Editor position for a byte offset in the source.
fn position(content: &text_editor::Content, mut offset: usize) -> text_editor::Position {
    for (line, text) in content.lines().enumerate() {
        let next = text.text.len() + text.ending.as_str().len();
        // An offset inside a line ending maps to the end of that line.
        if offset < next || text.ending == text_editor::LineEnding::None {
            return text_editor::Position {
                line,
                column: offset.min(text.text.len()),
            };
        }
        offset -= next;
    }

    text_editor::Position { line: 0, column: 0 }
}

impl Probe {
    fn new(source: &str, findings: Vec<Range<usize>>) -> Self {
        Self {
            content: text_editor::Content::with_text(source),
            findings,
            active: None,
            popup: None,
            log: false,
        }
    }

    fn update(&mut self, message: Message) -> Task<Message> {
        match message {
            Message::Edit(action) => {
                let is_edit = action.is_edit();
                self.content.perform(action);

                // Ranges are stale after an edit. NAT-006 owns rebasing.
                if is_edit {
                    self.findings.clear();
                    self.active = None;
                    self.popup = None;
                }

                if self.log {
                    let caret = offset(&self.content, self.content.cursor().position);
                    println!("caret {caret} edit {is_edit}");
                }
            }
            Message::Review(Review::Dismiss) => {
                self.popup = None;

                if self.log {
                    println!("dismiss");
                }
            }
            Message::Review(Review::Show {
                index,
                anchor,
                underline,
                by_key,
            }) => {
                self.active = Some(index);
                self.popup = Some(anchor);

                if self.log {
                    let range = &self.findings[index];
                    println!(
                        "show {index} {}..{} by_key {by_key} underline {:.1} {:.1} {:.1} {:.1}",
                        range.start,
                        range.end,
                        underline.x,
                        underline.y,
                        underline.width,
                        underline.height
                    );
                }

                // A click already placed the caret. Keys move it to the finding.
                if by_key {
                    self.content.move_to(text_editor::Cursor {
                        position: position(&self.content, self.findings[index].start),
                        selection: None,
                    });

                    return scroll_to(
                        SCROLL,
                        AbsoluteOffset {
                            x: None,
                            y: Some((anchor.y - 100.0).max(0.0)),
                        },
                    );
                }
            }
        }

        Task::none()
    }

    fn view(&self) -> Element<'_, Message> {
        let editor = text_editor(&self.content)
            .on_action(Message::Edit)
            .size(TEXT_SIZE)
            .padding(PADDING)
            .wrapping(text::Wrapping::Word)
            .height(Shrink);

        let annotated = Annotated {
            editor: editor.into(),
            source: self.content.text(),
            findings: &self.findings,
            active: self.active,
            popup_open: self.popup.is_some(),
            on_review: Message::Review,
        };

        // The spacer leaves room for a popup under the last line.
        let base = column![annotated, Space::new().height(140)];
        let mut layers = stack![base];

        if let (Some(anchor), Some(index)) = (self.popup, self.active) {
            layers = layers.push(pin(self.popup_card(index)).position(anchor));
        }

        let status = format!(
            "{} findings. F8 next, Shift+F8 previous, Escape close.",
            self.findings.len()
        );

        column![
            scrollable(layers).id(SCROLL).height(iced::Fill),
            text(status)
        ]
        .spacing(8)
        .padding(12)
        .into()
    }

    fn popup_card(&self, index: usize) -> Element<'_, Message> {
        let range = &self.findings[index];
        let source = self.content.text();
        let close = button("Close").on_press(Message::Review(Review::Dismiss));
        let body = column![
            text(format!("Finding {} of {}", index + 1, self.findings.len())),
            text(source[range.clone()].to_owned()),
            row![close],
        ]
        .spacing(6);

        opaque(
            container(body)
                .width(POPUP_WIDTH)
                .padding(10)
                .style(container::bordered_box),
        )
    }
}
