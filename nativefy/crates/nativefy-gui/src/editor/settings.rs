//! The settings panel and the personal dictionary.

use iced::widget::operation;
use iced::widget::{Space, button, column, container, row, scrollable, text};
use iced::{Element, Fill, Task};
use nativefy_core::Code;
use nativefy_engine::Dialect as Checked;
use nativefy_settings::{Dialect, Preferences, Theme};

use super::review::{PANEL_WIDTH, plural};
use super::{EDITOR_ID, Editor, Message, Side, pick_save};

const DELAYS: [u32; 4] = [200, 400, 800, 1500];
const THEMES: [(Theme, &str); 3] = [
    (Theme::System, "System"),
    (Theme::Light, "Light"),
    (Theme::Dark, "Dark"),
];
/// Terms shown at once, around the selected one.
const TERMS: usize = 100;

impl Editor {
    pub(super) fn change_settings(&mut self, message: Message) -> Task<Message> {
        match message {
            Message::TogglePanel => {
                self.side = match self.side {
                    Side::Review => Side::Hidden,
                    Side::Settings | Side::Hidden => Side::Review,
                };
                return self.reveal();
            }
            Message::ToggleSettings => {
                self.side = match self.side {
                    Side::Settings => Side::Review,
                    Side::Review | Side::Hidden => Side::Settings,
                };
                self.session.popup = false;
            }
            Message::Theme(theme) => {
                self.store(Preferences {
                    theme,
                    ..self.settings.clone()
                });
            }
            Message::Dialect(dialect) => self.set_dialect(dialect),
            Message::Delay(analysis_delay_ms) => self.set_delay(analysis_delay_ms),
            Message::RemoveTerm(Some(index)) => self.remove_term(index),
            // The keys below act only where their setting is shown.
            _ if self.side != Side::Settings => return Task::none(),
            Message::NextTheme => {
                let at = THEMES.iter().position(|t| t.0 == self.settings.theme);
                let theme = THEMES[(at.unwrap_or(0) + 1) % THEMES.len()].0;
                self.store(Preferences {
                    theme,
                    ..self.settings.clone()
                });
            }
            Message::NextDialect => self.set_dialect(match self.settings.dialect {
                Dialect::EnUs => Dialect::EnGb,
                Dialect::EnGb => Dialect::EnUs,
            }),
            Message::NextDelay => {
                let next = DELAYS
                    .iter()
                    .find(|&&d| d > self.settings.analysis_delay_ms);
                self.set_delay(*next.unwrap_or(&DELAYS[0]));
            }
            Message::ToggleReopen => {
                self.store(Preferences {
                    reopen_last_file: !self.settings.reopen_last_file,
                    ..self.settings.clone()
                });
            }
            Message::ToggleOffline => self.set_strict(!self.settings.strict_offline),
            Message::ToggleShortcut => self.toggle_shortcut(),
            Message::ToggleDiagnostics => {
                let diagnostics = !self.settings.diagnostics;
                self.diagnostics.set_enabled(diagnostics);
                self.store(Preferences {
                    diagnostics,
                    ..self.settings.clone()
                });
            }
            Message::SaveDiagnostics if self.diagnostics.enabled() && !self.picking => {
                self.picking = true;
                return pick_save(None, "nativefy-diagnostics.txt".into())
                    .map(Message::DiagnosticsPicked);
            }
            Message::StepTerm(forward) => {
                let count = self.worker.config().terms.len();
                if count > 0 {
                    let step = if forward { 1 } else { count - 1 };
                    self.term = (self.term.min(count - 1) + step) % count;
                }
            }
            Message::RemoveTerm(None) => self.remove_term(self.term),
            _ => {}
        }
        operation::focus(EDITOR_ID)
    }

    /// Uses the settings and tries to save them. True if they were saved.
    pub(super) fn store(&mut self, preferences: Preferences) -> bool {
        self.settings = preferences.clone();
        let Some(store) = &mut self.preferences else {
            return false;
        };
        if let Err(error) = store.save(preferences) {
            self.diagnostics.count(Code::PreferencesFailed);
            self.notice = Some(format!("Not saved for the next start. {error}"));
            return false;
        }
        true
    }

    /// Blocking takes effect at once. Unblocking only once it is saved.
    fn set_strict(&mut self, strict_offline: bool) {
        if strict_offline {
            self.network.set_strict(true);
        }
        let previous = self.settings.clone();
        if self.store(Preferences {
            strict_offline,
            ..previous.clone()
        }) {
            self.network.set_strict(strict_offline);
        } else if !strict_offline {
            self.settings = previous;
            self.notice =
                Some("Strict Offline Mode stays on. The change could not be saved.".into());
        }
    }

    fn set_dialect(&mut self, dialect: Dialect) {
        if dialect == self.settings.dialect {
            return;
        }
        self.store(Preferences {
            dialect,
            ..self.settings.clone()
        });
        let mut config = self.worker.config().clone();
        config.dialect = match dialect {
            Dialect::EnUs => Checked::American,
            Dialect::EnGb => Checked::British,
        };
        self.reconfigure(config);
    }

    fn set_delay(&mut self, analysis_delay_ms: u32) {
        self.worker.set_delay(analysis_delay_ms);
        self.store(Preferences {
            analysis_delay_ms,
            ..self.settings.clone()
        });
    }

    fn remove_term(&mut self, index: usize) {
        let Some(term) = self.worker.config().terms.get(index).cloned() else {
            return;
        };
        if self.change_terms(|store| store.remove(&term)) {
            self.notice = Some(format!("Removed “{term}” from your dictionary."));
            let left = self.worker.config().terms.len();
            self.term = self.term.min(left.saturating_sub(1));
        }
    }

    pub(super) fn settings_view(&self) -> Element<'_, Message> {
        let choice = |name: String, chosen: bool, message| {
            button(text(name).size(14))
                .style(if chosen {
                    button::primary
                } else {
                    button::secondary
                })
                .on_press(message)
        };
        let now = &self.settings;
        let title = row![
            text("Settings").size(18),
            Space::new().width(Fill),
            choice("Close (Esc)".into(), false, Message::ToggleSettings),
        ]
        .align_y(iced::Center);
        let themes = THEMES.map(|(theme, name)| {
            choice(name.into(), now.theme == theme, Message::Theme(theme)).into()
        });
        let dialects =
            [(Dialect::EnUs, "American"), (Dialect::EnGb, "British")].map(|(dialect, name)| {
                choice(
                    name.into(),
                    now.dialect == dialect,
                    Message::Dialect(dialect),
                )
                .into()
            });
        let delays = DELAYS.map(|delay| {
            choice(
                delay.to_string(),
                now.analysis_delay_ms == delay,
                Message::Delay(delay),
            )
            .into()
        });
        let reopen = format!(
            "Reopen the last saved file: {}",
            if now.reopen_last_file { "on" } else { "off" }
        );

        let on = |on| if on { "on" } else { "off" };
        let offline = format!("Strict Offline Mode: {}", on(now.strict_offline));
        let enforced = if self.network.strict() {
            "Nativefy refuses network access in its own code."
        } else {
            "The network block is not enforced."
        };
        let global = format!("Global shortcut: {}", on(now.global_shortcut));
        let recording = format!("Diagnostics: {}", on(now.diagnostics));
        let report = button(text("Save report").size(14))
            .style(button::secondary)
            .on_press_maybe(now.diagnostics.then_some(Message::SaveDiagnostics));

        let terms = &self.worker.config().terms;
        let mut list = column![].spacing(4);
        let first = self.term / TERMS * TERMS;
        for (index, term) in terms.iter().enumerate().skip(first).take(TERMS) {
            let selected = index == self.term;
            let mark = if selected { "▸ " } else { "" };
            let name = container(text(format!("{mark}{term}")).size(14)).width(Fill);
            list = list.push(
                row![
                    name,
                    choice("Remove".into(), false, Message::RemoveTerm(Some(index)))
                ]
                .spacing(6)
                .align_y(iced::Center),
            );
        }
        let hint = if terms.is_empty() {
            "Empty. Add a word from a spelling issue with Ctrl+K."
        } else {
            "F2 and Shift+F2 select. Ctrl+Shift+K removes."
        };

        let body = column![
            text("Theme (Ctrl+T)"),
            row(themes).spacing(6),
            text("English (Ctrl+E)"),
            row(dialects).spacing(6),
            text("Check after a pause, ms (Ctrl+L)"),
            row(delays).spacing(6).wrap(),
            choice(reopen, now.reopen_last_file, Message::ToggleReopen),
            text("(Ctrl+Shift+O)").size(13),
            text(format!(
                "Personal dictionary: {}",
                plural(terms.len(), "word")
            )),
            text(hint).size(13),
            list,
            text("Quick Review from anywhere (Ctrl+Shift+G)"),
            choice(global, now.global_shortcut, Message::ToggleShortcut),
            text(self.shortcut_line()).size(13),
            text("Network (Ctrl+Shift+N)"),
            choice(offline, now.strict_offline, Message::ToggleOffline),
            text("Analysis always runs on this computer.").size(13),
            text(enforced).size(13),
            text("This version has no online features.").size(13),
            text("This is not an operating system sandbox.").size(13),
            text("Diagnostics (Ctrl+Shift+D)"),
            choice(recording, now.diagnostics, Message::ToggleDiagnostics),
            text("Counts and times only. Never sent.").size(13),
            report,
            text("(Ctrl+Shift+R)").size(13),
        ]
        .spacing(8);

        column![title, scrollable(body).height(Fill).spacing(2)]
            .spacing(8)
            .width(PANEL_WIDTH)
            .into()
    }
}
