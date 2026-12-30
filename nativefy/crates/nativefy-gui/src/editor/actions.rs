//! The action menu that the global shortcut opens, and the way back to the
//! program it was pressed in. Nothing is read before the user chooses.

use iced::widget::{button, column, operation, row, text};
use iced::{Element, Task};
use nativefy_platform::{AccessError, Field, Origin, Selected};
use nativefy_settings::Preferences;

use super::annotate::Label;
use super::keys::Command;
use super::quick::Source;
use super::{EDITOR_ID, Editor, Message};

/// In the order of their digits. Enter takes the first.
const ACTIONS: [(&str, Choice); 6] = [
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
    ("Never read from", Choice::Exclude),
];

/// Never read, whatever the settings say.
const PASSWORD_MANAGERS: [&str; 12] = [
    "keepassxc",
    "keepass2",
    "keepassx",
    "bitwarden",
    "bitwarden-app",
    "1password",
    "enpass",
    "Enpass",
    "proton-pass",
    "seahorse",
    "kwalletmanager",
    "kwalletmanager5",
];

#[derive(Clone, Copy, Debug, PartialEq)]
enum Choice {
    Check(Source),
    /// Only the window. Nothing is read.
    Open,
    Exclude,
}

/// One use of the global shortcut.
pub struct Trip {
    origin: Origin,
    /// The window was closed or minimized before.
    away: bool,
    /// Quick Review was the visible view.
    quick: bool,
}

/// The selection that the text of Quick Review came from.
#[derive(Clone, Debug, PartialEq)]
pub struct Target {
    pub app: String,
    pub field: Field,
    pub selected: Selected,
}

impl Editor {
    /// Finds out where the user is before the window takes the focus.
    pub(super) fn find_origin(&mut self) -> Task<Message> {
        match &self.platform {
            Some(platform) if !self.focused => Task::perform(platform.locate(), Message::Located),
            _ => self.located(Origin::default()),
        }
    }

    /// Brings the window forward and asks what to do. The view stays.
    pub(super) fn located(&mut self, origin: Origin) -> Task<Message> {
        // An answer still on its way belongs to the last one.
        self.quick.requests += 1;
        self.quick.awaiting = None;
        let open = self.quick.trip.take().filter(|_| self.actions);
        self.quick.trip = Some(Trip {
            origin,
            away: self.hidden || self.minimized || open.is_some_and(|old| old.away),
            quick: self.quick.shown,
        });
        self.menu = None;
        self.capturing = None;
        self.session.popup = false;
        self.actions = true;
        let title = self.title();
        Task::batch([self.raise(title), operation::focus(EDITOR_ID)])
    }

    fn origin(&self) -> Option<&Origin> {
        self.quick.trip.as_ref().map(|trip| &trip.origin)
    }

    /// Why the selection may not be read.
    pub(super) fn barred(&self) -> Option<String> {
        let excluded = &self.settings.excluded_apps;
        let origin = self.origin();
        if origin.is_some_and(|origin| origin.protected) {
            return Some("The focus was in a password field, so nothing is read.".into());
        }
        match origin.and_then(|origin| origin.app.as_deref()) {
            Some(app) if PASSWORD_MANAGERS.contains(&app) || excluded.iter().any(|e| e == app) => {
                Some(format!("{app} is excluded, so nothing is read."))
            }
            None if !excluded.is_empty() => {
                Some("The program is unknown and you exclude some, so nothing is read.".into())
            }
            _ => None,
        }
    }

    pub(super) fn choose(&mut self, index: usize) -> Task<Message> {
        let Some((_, choice)) = ACTIONS.get(index) else {
            return operation::focus(EDITOR_ID);
        };
        match *choice {
            Choice::Check(source @ Source::Selection(_)) if self.barred().is_none() => {
                match self.origin().and_then(|origin| origin.field.clone()) {
                    Some(field) => {
                        self.show_view(true);
                        self.quick.awaiting = None;
                        self.quick.requests += 1;
                        let request = self.quick.requests;
                        let read = Task::perform(field.read(), move |found| {
                            Message::Read(request, source, found)
                        });
                        Task::batch([read, operation::focus(EDITOR_ID)])
                    }
                    None => self.check(source),
                }
            }
            Choice::Check(source) => self.check(source),
            Choice::Open => {
                self.quick.trip = None;
                operation::focus(EDITOR_ID)
            }
            Choice::Exclude => {
                self.exclude();
                operation::focus(EDITOR_ID)
            }
        }
    }

    fn exclude(&mut self) {
        let app = self.origin().and_then(|origin| origin.app.clone());
        let Some(app) = app.filter(|_| self.barred().is_none()) else {
            return;
        };
        let mut excluded_apps = self.settings.excluded_apps.clone();
        excluded_apps.push(app.clone());
        if self.store(Preferences {
            excluded_apps,
            ..self.settings.clone()
        }) {
            self.notice = Some(format!(
                "Nothing is read from {app} any more. Settings can change that."
            ));
        }
    }

    /// The selection as the other program told it.
    pub(super) fn read(
        &mut self,
        request: u64,
        source: Source,
        found: Result<Selected, AccessError>,
    ) -> Task<Message> {
        if request != self.quick.requests {
            return Task::none();
        }
        let Some(Origin {
            app: Some(app),
            field: Some(field),
            ..
        }) = self.origin().cloned()
        else {
            return Task::none();
        };
        match found {
            Ok(selected) => {
                let text = selected.text.clone();
                let target = Target {
                    app,
                    field,
                    selected,
                };
                self.received(source, Some(text), Some(Box::new(target)))
            }
            // The system selection would be an old one.
            Err(AccessError::NothingSelected) => {
                self.notice = Some(format!("Nothing is selected in {app}."));
                Task::none()
            }
            Err(_) => self.check(source),
        }
    }

    /// Writes the text back, once.
    pub(super) fn replace_original(&mut self) -> Task<Message> {
        if !self.quick.shown || !self.editable() {
            return Task::none();
        }
        let new = self.session.document.text().to_owned();
        let same = |target: &Target| target.selected.text == new;
        if self.quick.target.as_deref().is_some_and(same) {
            self.notice = Some("Not replaced. The text is the same.".into());
            return Task::none();
        }
        if new.is_empty() {
            self.notice = Some("Not replaced. There is no text.".into());
            return Task::none();
        }
        // Taken, so that no second write can follow.
        let Some(target) = self.quick.target.take() else {
            self.notice = Some(format!(
                "This text cannot be written back. {} copies it.",
                self.keys.of(Command::QuickCopy)
            ));
            return Task::none();
        };
        self.notice = Some(format!("Replacing in {}…", target.app));
        self.session.document.break_undo_group();
        self.quick.writing = Some(self.session.document.snapshot());
        let app = target.app;
        Task::perform(target.field.replace(target.selected, new), move |result| {
            Message::Replaced(app.clone(), result)
        })
    }

    pub(super) fn replaced(&mut self, app: &str, result: Result<(), AccessError>) -> Task<Message> {
        let Some(written) = self.quick.writing.take() else {
            return Task::none();
        };
        let reason = match result {
            Ok(()) => {
                self.quick.clean = written;
                self.notice = Some(format!("Replaced in {app}. Undo there takes two steps."));
                // New work or a question keeps the window.
                if self.quick_dirty() || self.asks() || self.actions {
                    return Task::none();
                }
                return self.go_back();
            }
            Err(AccessError::Uncertain) => {
                self.notice = Some(format!(
                    "The change in {app} could not be confirmed. Look there first. It may hold the old and the new text."
                ));
                return Task::none();
            }
            Err(AccessError::Changed) => "the text or the selection changed there",
            Err(AccessError::ReadOnly) => "the text there is read-only now",
            Err(AccessError::Refused) => "it refused the change",
            Err(_) => "it does not answer",
        };
        self.notice = Some(format!(
            "Nothing was replaced in {app}, because {reason}. {} copies the text.",
            self.keys.of(Command::QuickCopy)
        ));
        Task::none()
    }

    /// Leaves the window as it was before the shortcut.
    pub(super) fn go_back(&mut self) -> Task<Message> {
        let Some(trip) = self.quick.trip.take() else {
            return operation::focus(EDITOR_ID);
        };
        self.show_view(trip.quick);
        if trip.away {
            return self.hide();
        }
        operation::focus(EDITOR_ID)
    }

    pub(super) fn actions_view(&self) -> Element<'_, Message> {
        let barred = self.barred();
        let app = self.origin().and_then(|origin| origin.app.as_deref());
        let free = barred.is_none();
        let choices = ACTIONS
            .iter()
            .enumerate()
            .filter_map(|(i, (name, choice))| {
                let reads = matches!(choice, Choice::Check(Source::Selection(_)));
                let name = match (choice, app) {
                    (Choice::Exclude, Some(app)) if free => format!("{name} {app}"),
                    (Choice::Exclude, _) => return None,
                    _ => (*name).to_owned(),
                };
                let key = i + 1;
                let choice = button(text(format!("{name} ({key})")))
                    .on_press_maybe((!reads || free).then_some(Message::Choose(i)));
                Some(choice.into())
            });
        let question = match app {
            Some(app) => format!("What should Nativefy do with the text selected in {app}?"),
            None => "What should Nativefy do with the selected text?".into(),
        };
        let note = barred
            .unwrap_or_else(|| "All of this stays on this computer. Enter takes the first.".into());
        column![
            text(question),
            row(choices)
                .push(
                    button("Cancel (Esc)")
                        .style(button::secondary)
                        .on_press(Message::Cancel)
                )
                .spacing(6)
                .wrap(),
            text(note).size(13),
        ]
        .spacing(8)
        .into()
    }
}
