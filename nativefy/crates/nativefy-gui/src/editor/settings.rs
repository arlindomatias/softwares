//! The settings panel and the personal dictionary.

use std::sync::Arc;

use iced::widget::operation;
use iced::widget::{
    Space, button, column, container, keyed_column, row, scrollable, text, text_input,
};
use iced::{Element, Fill, Task};
use nativefy_core::Code;
use nativefy_engine::{Config, Substitution};
use nativefy_settings::{Dialect, Preferences, Release, Rigor, Theme};

use super::analysis::checks;
use super::keys::{Command, Keymap, Press};
use super::look::OPTIONS;
use super::review::{PANEL_WIDTH, plural};
use super::{EDITOR_ID, Editor, Message, Side, pick_save};

const DELAYS: [u32; 4] = [200, 400, 800, 1500];
const THEMES: [(Theme, &str); 3] = [
    (Theme::System, "System"),
    (Theme::Light, "Light"),
    (Theme::Dark, "Dark"),
];
const RIGORS: [(Rigor, &str); 3] = [
    (Rigor::Conservative, "Conservative"),
    (Rigor::Balanced, "Balanced"),
    (Rigor::Strict, "Strict"),
];
const RELEASES: [(Release, &str); 4] = [
    (Release::AtOnce, "At once"),
    (Release::OneMinute, "1 minute"),
    (Release::FiveMinutes, "5 minutes"),
    (Release::Never, "Never"),
];
const LISTS: [(List, &str); 9] = [
    (List::General, "General"),
    (List::View, "View"),
    (List::Words, "Dictionary"),
    (List::Substitutions, "Substitutions"),
    (List::Rules, "Rules"),
    (List::Keys, "Shortcuts"),
    (List::Apps, "Exclusions"),
    (List::Packs, "Packs"),
    (List::Background, "Background"),
];
const SETTINGS_ID: &str = "settings";
const FROM_ID: &str = "from";
const TO_ID: &str = "to";
/// Entries shown at once, around the selected one.
const TERMS: usize = 100;

/// The pages of the settings. All but the first and the last hold a list.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum List {
    #[default]
    General,
    View,
    Words,
    Substitutions,
    Rules,
    Keys,
    Apps,
    Packs,
    Background,
}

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
            Message::Rigor(rigor) => self.set_rigor(rigor),
            Message::Release(release) => self.set_release(release),
            Message::List(list) => self.show_list(list),
            Message::RemoveTerm(Some(index)) if self.list == List::Packs => {
                return self.act_on_pack(index);
            }
            Message::RemoveTerm(Some(index)) => self.act_on_entry(index),
            Message::NewSubstitution => {
                self.side = Side::Settings;
                self.session.popup = false;
                self.show_list(List::Substitutions);
                return operation::focus(FROM_ID);
            }
            // The focus stays in the field.
            Message::DraftFrom(from) => {
                self.draft.0 = from;
                return Task::none();
            }
            Message::DraftTo(to) => {
                self.draft.1 = to;
                return Task::none();
            }
            Message::DraftNext => return operation::focus(TO_ID),
            Message::AddSubstitution => return self.add_substitution(),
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
            Message::NextRigor => {
                let at = RIGORS.iter().position(|r| r.0 == self.settings.rigor);
                self.set_rigor(RIGORS[(at.unwrap_or(0) + 1) % RIGORS.len()].0);
            }
            Message::NextList => {
                let at = LISTS.iter().position(|l| l.0 == self.list);
                self.show_list(LISTS[(at.unwrap_or(0) + 1) % LISTS.len()].0);
            }
            Message::ToggleAutocorrect => {
                self.show_list(List::Substitutions);
                self.store(Preferences {
                    autocorrect: !self.settings.autocorrect,
                    ..self.settings.clone()
                });
            }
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
            Message::ToggleKeepRunning => {
                self.show_list(List::Background);
                self.toggle_keep_running();
            }
            Message::TogglePowerSaving => {
                self.show_list(List::Background);
                self.store(Preferences {
                    power_saving: !self.settings.power_saving,
                    ..self.settings.clone()
                });
                self.worker.set_options(&self.settings);
            }
            Message::NextRelease => {
                self.show_list(List::Background);
                let at = RELEASES.iter().position(|r| r.0 == self.settings.release);
                self.set_release(RELEASES[(at.unwrap_or(0) + 1) % RELEASES.len()].0);
            }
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
                let count = self.entries();
                if count > 0 {
                    let step = if forward { 1 } else { count - 1 };
                    self.term = (self.term.min(count - 1) + step) % count;
                    // Near enough, since entries differ in height.
                    let shown =
                        count.min(self.term / TERMS * TERMS + TERMS) - self.term / TERMS * TERMS;
                    let y = (self.term % TERMS) as f32 / shown.max(2).saturating_sub(1) as f32;
                    return Task::batch([
                        operation::focus(EDITOR_ID),
                        operation::snap_to(SETTINGS_ID, operation::RelativeOffset { x: 0.0, y }),
                    ]);
                }
            }
            Message::RemoveTerm(None) if self.list == List::Packs => {
                return self.act_on_pack(self.term);
            }
            Message::RemoveTerm(None) => self.act_on_entry(self.term),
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
        self.change_checks(Preferences {
            dialect,
            ..self.settings.clone()
        });
    }

    fn set_rigor(&mut self, rigor: Rigor) {
        if rigor != self.settings.rigor {
            self.change_checks(Preferences {
                rigor,
                ..self.settings.clone()
            });
        }
    }

    /// Stores a choice and checks the text again with it.
    fn change_checks(&mut self, preferences: Preferences) -> bool {
        let saved = self.store(preferences);
        let terms = self.worker.config().terms.clone();
        let packs = Arc::clone(&self.worker.config().packs);
        self.reconfigure(Config {
            packs,
            ..checks(&self.settings, terms)
        });
        saved
    }

    /// Turns a rule off, or on again.
    pub(super) fn switch_rule(&mut self, rule: &str) {
        let mut disabled_rules = self.settings.disabled_rules.clone();
        let on = disabled_rules.iter().any(|off| off == rule);
        if on {
            disabled_rules.retain(|off| off != rule);
        } else {
            disabled_rules.push(rule.to_owned());
        }
        if self.change_checks(Preferences {
            disabled_rules,
            ..self.settings.clone()
        }) && !on
        {
            self.notice = Some("Rule turned off. Settings can turn it on again.".into());
        }
    }

    fn add_substitution(&mut self) -> Task<Message> {
        let (from, to) = self.draft.clone();
        let added = Substitution {
            from: from.trim().to_owned(),
            to: to.trim().to_owned(),
        };
        if let Some(problem) = added.problem() {
            self.notice = Some(format!("Not added. {problem}"));
            return operation::focus(FROM_ID);
        }
        let mut substitutions = self.settings.substitutions.clone();
        // A new choice for the same text replaces the old one.
        substitutions.retain(|old| old.0 != added.from);
        substitutions.push((added.from, added.to));
        self.term = substitutions.len() - 1;
        if self.change_checks(Preferences {
            substitutions,
            ..self.settings.clone()
        }) {
            self.notice = None;
        }
        self.draft = Default::default();
        operation::focus(FROM_ID)
    }

    fn show_list(&mut self, list: List) {
        if list != self.list {
            self.list = list;
            self.term = 0;
        }
    }

    fn entries(&self) -> usize {
        match self.list {
            List::General | List::Background => 0,
            List::View => OPTIONS,
            List::Words => self.worker.config().terms.len(),
            List::Substitutions => self.settings.substitutions.len(),
            List::Apps => self.settings.excluded_apps.len(),
            List::Packs => self.packs.rows().len(),
            List::Rules => nativefy_engine::rules().len(),
            // The last one resets all.
            List::Keys => Command::ALL.len() + 1,
        }
    }

    /// Removes a word or substitution, or switches a rule.
    fn act_on_entry(&mut self, index: usize) {
        match self.list {
            List::General | List::Packs | List::Background => {}
            List::View => {
                self.term = index;
                self.next_option(index);
            }
            List::Keys => {
                self.term = index;
                self.capturing = Command::ALL.get(index).copied();
                self.notice = None;
                if self.capturing.is_none() {
                    self.set_keys(Keymap::default());
                    self.notice = Some("All shortcuts are the default ones.".into());
                }
            }
            List::Words => self.remove_term(index),
            List::Substitutions if index < self.settings.substitutions.len() => {
                let mut substitutions = self.settings.substitutions.clone();
                let (from, _) = substitutions.remove(index);
                self.term = self.term.min(substitutions.len().saturating_sub(1));
                if self.change_checks(Preferences {
                    substitutions,
                    ..self.settings.clone()
                }) {
                    self.notice = Some(format!("Removed the substitution of “{from}”."));
                }
            }
            List::Substitutions => {}
            List::Apps if index < self.settings.excluded_apps.len() => {
                let mut excluded_apps = self.settings.excluded_apps.clone();
                let app = excluded_apps.remove(index);
                self.term = self.term.min(excluded_apps.len().saturating_sub(1));
                if self.store(Preferences {
                    excluded_apps,
                    ..self.settings.clone()
                }) {
                    self.notice = Some(format!("{app} is no longer excluded."));
                }
            }
            List::Apps => {}
            List::Rules => {
                if let Some(rule) = nativefy_engine::rules().get(index) {
                    self.term = index;
                    self.notice = None;
                    self.switch_rule(rule.name);
                }
            }
        }
    }

    /// Takes the key pressed for a command. A refused key asks again.
    pub(super) fn capture(&mut self, command: Command, press: &Press) {
        let mut keys = self.keys.clone();
        match keys.assign(command, press) {
            Ok(()) => {
                self.notice = Some(keys.hint(command.name(), command));
                self.set_keys(keys);
            }
            Err(problem) => {
                self.notice = Some(format!("Not changed. {problem}"));
                self.capturing = Some(command);
            }
        }
    }

    fn set_keys(&mut self, keys: Keymap) {
        self.keys = keys;
        self.store(Preferences {
            keys: self.keys.stored(),
            ..self.settings.clone()
        });
    }

    fn set_delay(&mut self, analysis_delay_ms: u32) {
        self.store(Preferences {
            analysis_delay_ms,
            ..self.settings.clone()
        });
        self.worker.set_options(&self.settings);
    }

    fn set_release(&mut self, release: Release) {
        self.store(Preferences {
            release,
            ..self.settings.clone()
        });
        self.worker.set_options(&self.settings);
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
        let (now, keys) = (&self.settings, &self.keys);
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

        let rigors = RIGORS.map(|(rigor, name)| {
            choice(name.into(), now.rigor == rigor, Message::Rigor(rigor)).into()
        });
        let shown = match now.rigor {
            Rigor::Conservative => "Shows only what Fix all may apply.",
            Rigor::Balanced => "Also shows probable issues.",
            Rigor::Strict => "Also shows doubtful issues. Many are wrong.",
        };
        let lists = LISTS
            .map(|(list, name)| choice(name.into(), self.list == list, Message::List(list)).into());

        let body = column![
            text(keys.hint("Theme", Command::Theme)),
            row(themes).spacing(6),
            text(keys.hint("English", Command::English)),
            row(dialects).spacing(6),
            text(keys.hint("Quick Review from anywhere", Command::Shortcut)),
            choice(global, now.global_shortcut, Message::ToggleShortcut),
            text(self.shortcut_line()).size(13),
            text(keys.hint("Check after a pause, ms", Command::Delay)),
            row(delays).spacing(6).wrap(),
            choice(reopen, now.reopen_last_file, Message::ToggleReopen),
            text(format!("({})", keys.of(Command::Reopen))).size(13),
            text(keys.hint("Rigor", Command::Rigor)),
            row(rigors).spacing(6).wrap(),
            text(shown).size(13),
            text(keys.hint("Network", Command::Offline)),
            choice(offline, now.strict_offline, Message::ToggleOffline),
            text("Analysis always runs on this computer.").size(13),
            text(enforced).size(13),
            text("Only the Packs page goes online, when you ask.").size(13),
            text("This is not an operating system sandbox.").size(13),
            text(keys.hint("Diagnostics", Command::Diagnostics)),
            choice(recording, now.diagnostics, Message::ToggleDiagnostics),
            text("Counts and times only. Never sent.").size(13),
            report,
            text(format!("({})", keys.of(Command::DiagnosticReport))).size(13),
        ]
        .spacing(8);

        let body: Element<_> = match self.list {
            List::General => body.into(),
            List::Background => self.background_view(),
            list => self.list_view(list),
        };
        // Each page has its own scroll position.
        let page = keyed_column([(
            self.list as usize,
            scrollable(body)
                .id(SETTINGS_ID)
                .height(Fill)
                .spacing(2)
                .into(),
        )])
        .height(Fill);
        column![
            title,
            text(keys.hint("Pages", Command::NextPage)).size(13),
            row(lists).spacing(6).wrap(),
            page
        ]
        .spacing(8)
        .width(PANEL_WIDTH)
        .into()
    }

    /// What the program does without its window or without work.
    fn background_view(&self) -> Element<'_, Message> {
        let (now, keys) = (&self.settings, &self.keys);
        let keeping = format!("Keep running in the tray: {}", on(now.keep_running));
        let saving = format!("Power saving: {}", on(now.power_saving));
        let releases = RELEASES.map(|(release, name)| {
            choice(
                name.into(),
                now.release == release,
                Message::Release(release),
            )
            .into()
        });
        column![
            text(keys.hint("When the window closes", Command::KeepRunning)),
            choice(keeping, now.keep_running, Message::ToggleKeepRunning),
            text(self.closing_line()).size(13),
            choice(keys.hint("Quit", Command::Quit), false, Message::Quit),
            text(keys.hint("Power", Command::PowerSaving)),
            choice(saving, now.power_saving, Message::TogglePowerSaving),
            text("Waits longer before each check. Counts wait too.").size(13),
            text(keys.hint("Free the checker when idle", Command::Release)),
            row(releases).spacing(6).wrap(),
            text("It uses about 120 MB. Loading it again takes a second.").size(13),
        ]
        .spacing(8)
        .into()
    }

    /// The chosen list, with one page around the selected entry.
    fn list_view(&self, list: List) -> Element<'_, Message> {
        let small = |name: String, index| {
            button(text(name).size(14))
                .style(button::secondary)
                .on_press(Message::RemoveTerm(Some(index)))
        };
        let options = self.view_options();
        let packs = self.packs.rows();
        let count = self.entries();
        let words = &self.worker.config().terms;
        let first = self.term / TERMS * TERMS;
        let entries = (first..count.min(first + TERMS)).map(|index| {
            let (name, action) = match list {
                List::General | List::Background | List::Words => {
                    (words[index].clone(), "Remove".into())
                }
                List::Packs => (packs[index].0.clone(), packs[index].1.into()),
                List::View => (options[index].0.into(), options[index].1.clone()),
                List::Keys => match Command::ALL.get(index) {
                    Some(&command) if self.capturing == Some(command) => {
                        (command.name().into(), "Press a key…".into())
                    }
                    Some(&command) => (command.name().into(), self.keys.of(command).to_string()),
                    None => ("All shortcuts".into(), "Reset".into()),
                },
                List::Substitutions => {
                    let (from, to) = &self.settings.substitutions[index];
                    (format!("{from} → {to}"), "Remove".into())
                }
                List::Apps => (self.settings.excluded_apps[index].clone(), "Remove".into()),
                List::Rules => {
                    let rule = &nativefy_engine::rules()[index];
                    let off = self.settings.disabled_rules.iter().any(|r| r == rule.name);
                    let name = format!("{}: {}", rule.capability, rule.explanation);
                    (name, if off { "Off" } else { "On" }.into())
                }
            };
            let mark = if index == self.term { "▸ " } else { "" };
            let name = container(text(format!("{mark}{name}")).size(14)).width(Fill);
            row![name, small(action, index)]
                .spacing(6)
                .align_y(iced::Center)
                .into()
        });
        let entries = column(entries).spacing(4);
        let moves = format!(
            "{} and {} select. {}",
            self.keys.of(Command::NextEntry),
            self.keys.of(Command::PreviousEntry),
            self.keys.of(Command::ActOnEntry)
        );
        let (title, hint) = match list {
            List::View => ("Window and text".into(), format!("{moves} changes.")),
            List::Keys => (
                "Shortcuts".into(),
                format!("{moves} takes a new key. Backspace then restores the default."),
            ),
            List::General | List::Background | List::Words => (
                format!("Personal dictionary: {}", plural(count, "word")),
                if count == 0 {
                    format!(
                        "Empty. Add a word from a spelling issue with {}.",
                        self.keys.of(Command::AddWord)
                    )
                } else {
                    format!("{moves} removes.")
                },
            ),
            List::Substitutions => (
                plural(count, "substitution"),
                if count == 0 {
                    "Empty. Upper and lower case count.".into()
                } else {
                    format!("{moves} removes.")
                },
            ),
            List::Packs => (
                "Language packs".into(),
                format!("{} {moves} does what the button says.", self.packs_line()),
            ),
            List::Apps => (
                plural(count, "excluded program"),
                if count == 0 {
                    "Empty. The menu of the global shortcut can add a program. Password managers are always excluded.".into()
                } else {
                    format!(
                        "{moves} removes. The selection is also not read if the program cannot be identified."
                    )
                },
            ),
            List::Rules => (
                format!(
                    "{} turned off",
                    plural(self.settings.disabled_rules.len(), "rule")
                ),
                format!("{moves} switches."),
            ),
        };
        let page = column![text(title), text(hint).size(13)].spacing(8);
        if list == List::View {
            let mode = |name, command, message| {
                button(text(self.keys.hint(name, command)).size(14))
                    .style(button::secondary)
                    .on_press(message)
            };
            let full = mode(
                "Full screen",
                Command::Fullscreen,
                Message::ToggleFullscreen,
            );
            let focus = mode("Focus mode", Command::Focus, Message::ToggleFocus);
            return page
                .push(entries)
                .push(row![full, focus].spacing(6).wrap())
                .into();
        }
        if list != List::Substitutions {
            return page.push(entries).into();
        }
        let (from, to) = &self.draft;
        let on = self.settings.autocorrect;
        let autocorrect =
            button(text(format!("Autocorrect: {}", if on { "on" } else { "off" })).size(14))
                .style(if on {
                    button::primary
                } else {
                    button::secondary
                })
                .on_press(Message::ToggleAutocorrect);
        page.push(autocorrect)
            .push(
                text(format!(
                    "({}) Applies them to finished words as you type.",
                    self.keys.of(Command::Autocorrect)
                ))
                .size(13),
            )
            .push(text(self.keys.hint("New", Command::NewSubstitution)).size(13))
            .push(
                text_input("Replace this", from)
                    .id(FROM_ID)
                    .size(14)
                    .on_input(Message::DraftFrom)
                    .on_submit(Message::DraftNext),
            )
            .push(
                text_input("with this", to)
                    .id(TO_ID)
                    .size(14)
                    .on_input(Message::DraftTo)
                    .on_submit(Message::AddSubstitution),
            )
            .push(
                button(text("Add (Enter)").size(14))
                    .style(button::secondary)
                    .on_press(Message::AddSubstitution),
            )
            .push(entries)
            .into()
    }
}

fn on(on: bool) -> &'static str {
    if on { "on" } else { "off" }
}

fn choice<'a>(name: String, chosen: bool, message: Message) -> button::Button<'a, Message> {
    button(text(name).size(14))
        .style(if chosen {
            button::primary
        } else {
            button::secondary
        })
        .on_press(message)
}
