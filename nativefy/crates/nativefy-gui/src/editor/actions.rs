//! The action menu that the global shortcut opens. Nothing is read before the
//! user chooses.

use iced::widget::{button, column, operation, row, text};
use iced::{Element, Task};

use super::annotate::Label;
use super::quick::Source;
use super::{EDITOR_ID, Editor, Message};

/// In the order of their digits. Enter takes the first.
pub const ACTIONS: [(&str, Choice); 5] = [
    ("Analyze", Choice::Check(Source::Selection(None))),
    (
        "Fix spelling",
        Choice::Check(Source::Selection(Some(Label::Spelling))),
    ),
    (
        "Fix grammar",
        Choice::Check(Source::Selection(Some(Label::Grammar))),
    ),
    ("Analyze clipboard", Choice::Check(Source::Clipboard)),
    ("Open Nativefy", Choice::Open),
];

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Choice {
    Check(Source),
    /// Only the window. Nothing is read.
    Open,
}

impl Editor {
    /// Brings the window forward and asks what to do. The view stays.
    pub(super) fn open_actions(&mut self) -> Task<Message> {
        self.menu = None;
        self.capturing = None;
        self.session.popup = false;
        self.actions = true;
        let title = self.title();
        Task::batch([self.raise(title), operation::focus(EDITOR_ID)])
    }

    pub(super) fn choose(&mut self, index: usize) -> Task<Message> {
        match ACTIONS.get(index) {
            Some((_, Choice::Check(source))) => self.check(*source),
            _ => operation::focus(EDITOR_ID),
        }
    }

    pub(super) fn actions_view(&self) -> Element<'_, Message> {
        let choices = ACTIONS.iter().enumerate().map(|(i, (name, _))| {
            let key = i + 1;
            button(text(format!("{name} ({key})")))
                .on_press(Message::Choose(i))
                .into()
        });
        column![
            text("What should Nativefy do with the selected text?"),
            row(choices)
                .push(
                    button("Cancel (Esc)")
                        .style(button::secondary)
                        .on_press(Message::Cancel)
                )
                .spacing(6)
                .wrap(),
            text("All of this stays on this computer. Enter takes the first.").size(13),
        ]
        .spacing(8)
        .into()
    }
}
