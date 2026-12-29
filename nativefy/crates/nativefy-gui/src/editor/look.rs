//! How the document and the window look, and the edit menu.

use std::sync::Arc;

use iced::advanced::text::{LineHeight, Wrapping};
use iced::font::Family;
use iced::widget::text_editor::{Action, Edit};
use iced::widget::{button, column, container, opaque, operation, text};
use iced::{Element, Fill, Font, Point, Task, clipboard, window};
use nativefy_settings::{FontFamily, Preferences, View};

use super::annotate::{PADDING, Place};
use super::keys::Command;
use super::{EDITOR_ID, Editor, Message};

const ZOOMS: [u32; 9] = [70, 80, 90, 100, 110, 125, 150, 175, 200];
const SIZES: [u32; 7] = [12, 14, 16, 18, 20, 24, 28];
const SPACINGS: [u32; 5] = [100, 130, 150, 175, 200];
/// Rows of the view page.
pub const OPTIONS: usize = 6;

/// How the editor lays out its text. The mirror uses the same.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Look {
    pub font: Font,
    pub size: f32,
    pub spacing: LineHeight,
    pub wrapping: Wrapping,
    /// Width of the line numbers.
    pub gutter: f32,
}

impl Look {
    pub fn new(view: &View, lines: usize) -> Self {
        let size = view.font_size as f32;
        let digits = lines.max(1).ilog10() as f32 + 1.0;
        Self {
            font: Font {
                family: match view.font {
                    FontFamily::Sans => Family::SansSerif,
                    FontFamily::Serif => Family::Serif,
                    FontFamily::Mono => Family::Monospace,
                },
                ..Font::DEFAULT
            },
            size,
            spacing: LineHeight::Relative(view.line_spacing as f32 / 100.0),
            wrapping: if view.break_words {
                Wrapping::WordOrGlyph
            } else {
                Wrapping::Word
            },
            gutter: if view.line_numbers {
                digits * size * 0.7 + PADDING
            } else {
                0.0
            },
        }
    }
}

/// The value after `now`, and the first after the last.
fn next(values: &[u32], now: u32) -> u32 {
    *values.iter().find(|&&v| v > now).unwrap_or(&values[0])
}

/// What the edit menu does with the text.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Clip {
    Cut,
    Copy,
    Paste,
    SelectAll,
}

impl Editor {
    pub fn scale(&self) -> f32 {
        self.settings.view.zoom as f32 / 100.0
    }

    /// One step in or out, or back to normal.
    pub(super) fn zoom(&mut self, step: i8) {
        let now = self.settings.view.zoom;
        let zoom = match step {
            0 => Some(100),
            1.. => ZOOMS.iter().copied().find(|&z| z > now),
            _ => ZOOMS.iter().rev().copied().find(|&z| z < now),
        };
        if let Some(zoom) = zoom {
            self.set_view(View {
                zoom,
                ..self.settings.view
            });
        }
    }

    fn set_view(&mut self, view: View) {
        self.store(Preferences {
            view,
            ..self.settings.clone()
        });
    }

    /// The rows of the view page: a name and its value.
    pub(super) fn view_options(&self) -> [(&'static str, String); OPTIONS] {
        let view = &self.settings.view;
        let font = match view.font {
            FontFamily::Sans => "Sans serif",
            FontFamily::Serif => "Serif",
            FontFamily::Mono => "Monospace",
        };
        [
            ("Zoom", format!("{}%", view.zoom)),
            ("Font", font.into()),
            ("Font size", view.font_size.to_string()),
            ("Line spacing", format!("{}%", view.line_spacing)),
            (
                "Lines break",
                if view.break_words {
                    "anywhere"
                } else {
                    "between words"
                }
                .into(),
            ),
            (
                "Line numbers",
                if view.line_numbers { "on" } else { "off" }.into(),
            ),
        ]
    }

    pub(super) fn next_option(&mut self, index: usize) {
        let mut view = self.settings.view;
        match index {
            0 => view.zoom = next(&ZOOMS, view.zoom),
            1 => {
                view.font = match view.font {
                    FontFamily::Sans => FontFamily::Serif,
                    FontFamily::Serif => FontFamily::Mono,
                    FontFamily::Mono => FontFamily::Sans,
                }
            }
            2 => view.font_size = next(&SIZES, view.font_size),
            3 => view.line_spacing = next(&SPACINGS, view.line_spacing),
            4 => view.break_words = !view.break_words,
            5 => view.line_numbers = !view.line_numbers,
            _ => return,
        }
        self.set_view(view);
    }

    /// The desktop can also change the mode, so it is asked first.
    pub(super) fn toggle_fullscreen(&self) -> Task<Message> {
        window::oldest().and_then(|id| {
            window::mode(id).then(move |mode| {
                window::set_mode(
                    id,
                    if mode == window::Mode::Fullscreen {
                        window::Mode::Windowed
                    } else {
                        window::Mode::Fullscreen
                    },
                )
            })
        })
    }

    /// Opens the edit menu. `at` is a point of the editor.
    pub(super) fn open_menu(&mut self, at: Point) {
        self.session.popup = false;
        // A right click outside a selection also moves the caret.
        if self.session.content.selection().is_none() {
            let gutter = self.look().gutter;
            let inside = Point::new(at.x - PADDING - gutter, at.y - PADDING);
            self.edit(Action::Click(inside));
        }
        self.menu = Some(Place::At(at));
    }

    pub(super) fn look(&self) -> Look {
        Look::new(&self.settings.view, self.session.content.line_count())
    }

    pub(super) fn clip(&mut self, clip: Clip) -> Task<Message> {
        let focus = operation::focus(EDITOR_ID);
        let selected = self.session.content.selection();
        let work = match (clip, selected) {
            (Clip::SelectAll, _) => {
                self.session.content.perform(Action::SelectAll);
                Task::none()
            }
            (Clip::Paste, _) => clipboard::read().map(Message::Pasted),
            (Clip::Copy, Some(selected)) => clipboard::write(selected),
            (Clip::Cut, Some(selected)) if self.editable() => {
                self.edit(Action::Edit(Edit::Delete));
                clipboard::write(selected)
            }
            _ => Task::none(),
        };
        Task::batch([work, focus])
    }

    pub(super) fn pasted(&mut self, found: Option<String>) {
        if let Some(found) = found {
            self.edit(Action::Edit(Edit::Paste(Arc::new(found))));
        }
    }

    pub(super) fn menu_view(&self) -> Element<'_, Message> {
        let selected = self.session.content.selection().is_some();
        let free = self.editable();
        let item = |name: String, message: Message, enabled: bool| {
            button(text(name).size(14))
                .style(button::text)
                .width(Fill)
                .on_press_maybe(enabled.then_some(message))
        };
        let own =
            |name, command, message, enabled| item(self.keys.hint(name, command), message, enabled);
        let clip = |name: &str, clip, enabled| item(name.to_owned(), Message::Clip(clip), enabled);
        let menu = column![
            own("Undo", Command::Undo, Message::Undo, free),
            own("Redo", Command::Redo, Message::Redo, free),
            clip("Cut (Ctrl+X)", Clip::Cut, free && selected),
            clip("Copy (Ctrl+C)", Clip::Copy, selected),
            clip("Paste (Ctrl+V)", Clip::Paste, free),
            clip("Select all (Ctrl+A)", Clip::SelectAll, true),
            own("Find", Command::Find, Message::OpenFind(false), true),
            own("Replace", Command::Replace, Message::OpenFind(true), free),
        ];
        opaque(
            container(menu)
                .width(200)
                .padding(4)
                .style(container::bordered_box),
        )
    }
}
