//! The global shortcut and requests from later launches.

use iced::Task;
use nativefy_core::IDENTITY;
use nativefy_platform::{Event, Platform, Reason, ShortcutState, TrayAction};
use nativefy_settings::{Dialect, Preferences};

use super::quick::Source;
use super::{Editor, Message, Side};

impl Editor {
    /// Call once at the start. Asks for the shortcut only if the user chose it.
    pub fn connect(&mut self, platform: Platform) {
        if self.settings.global_shortcut {
            platform.bind_shortcut();
        }
        // Without it a hidden window could not be reached by a new launch.
        self.reachable = platform.single_instance_failure().is_none();
        self.platform = Some(platform);
        self.place_tray();
    }

    pub(super) fn desktop(&mut self, event: Event) -> Task<Message> {
        if let Event::Activated { token }
        | Event::ShowRequested { token }
        | Event::OpenRequested { token, .. } = &event
        {
            self.token = token.clone();
        }
        match event {
            Event::Activated { .. } if self.settings.global_shortcut && !self.shortcut_paused => {
                self.open_actions()
            }
            Event::Activated { .. } => Task::none(),
            Event::ShowRequested { .. } => self.raise(self.title()),
            Event::OpenRequested { path, .. } => {
                let before = self.title();
                let open = self.apply(Message::OpenFile(path));
                Task::batch([self.raise(before), open])
            }
            Event::TrayShown(shown) => {
                self.tray_shown = shown;
                Task::none()
            }
            Event::Tray(action) => self.tray_action(action),
            Event::Shortcut(state) => {
                // An answer can arrive after the user turned it off.
                if self.settings.global_shortcut {
                    if state == ShortcutState::Denied {
                        self.store(Preferences {
                            global_shortcut: false,
                            ..self.settings.clone()
                        });
                    }
                    self.shortcut = Some(state);
                }
                Task::none()
            }
        }
    }

    pub(super) fn toggle_shortcut(&mut self) {
        let on = !self.settings.global_shortcut;
        self.shortcut = None;
        self.shortcut_paused = false;
        self.store(Preferences {
            global_shortcut: on,
            ..self.settings.clone()
        });
        match &self.platform {
            Some(platform) if on => platform.bind_shortcut(),
            Some(platform) => platform.release_shortcut(),
            None => {}
        }
    }

    fn tray_action(&mut self, action: TrayAction) -> Task<Message> {
        let title = self.title();
        match action {
            TrayAction::Open => self.raise(title),
            TrayAction::AnalyzeClipboard => {
                self.actions = false;
                self.check(Source::Clipboard)
            }
            TrayAction::OpenFile => {
                self.show_view(false);
                self.raise_then(Message::Open)
            }
            TrayAction::British(british) => self.apply(Message::Dialect(if british {
                Dialect::EnGb
            } else {
                Dialect::EnUs
            })),
            TrayAction::PauseShortcut => {
                self.pause_shortcut();
                Task::none()
            }
            TrayAction::Settings => {
                self.focus = None;
                self.side = Side::Settings;
                self.session.popup = false;
                self.raise(title)
            }
            TrayAction::About => {
                self.notice = Some(format!(
                    "{} {}. An offline English proofreader. MIT license.",
                    IDENTITY.name,
                    env!("CARGO_PKG_VERSION")
                ));
                self.raise(title)
            }
            TrayAction::Quit => self.apply(Message::Quit),
        }
    }

    /// For this run only. The desktop gets the keys back meanwhile.
    fn pause_shortcut(&mut self) {
        if !self.settings.global_shortcut {
            return;
        }
        self.shortcut_paused = !self.shortcut_paused;
        self.shortcut = None;
        match &self.platform {
            Some(platform) if self.shortcut_paused => platform.release_shortcut(),
            Some(platform) => platform.bind_shortcut(),
            None => {}
        }
    }

    /// What the settings panel says about the shortcut.
    pub(super) fn shortcut_line(&self) -> String {
        if self.shortcut_paused {
            return "Paused from the tray menu, until you resume it there.".into();
        }
        match &self.shortcut {
            None if self.settings.global_shortcut => {
                "Waiting for the desktop. It may ask for your permission.".into()
            }
            None => "Checks text selected in another program.".into(),
            Some(ShortcutState::Bound(keys)) => {
                format!("Ready: {keys}. Select text elsewhere and press it to test.")
            }
            Some(ShortcutState::NotBound) => {
                "No key is assigned. Choose one in the desktop's shortcut settings.".into()
            }
            Some(ShortcutState::Denied) => "The desktop or you refused the shortcut.".into(),
            Some(ShortcutState::Unavailable(Reason::NotRegistered)) => {
                "Nativefy is not installed for this desktop. Its desktop file is missing.".into()
            }
            Some(ShortcutState::Unavailable(reason)) => {
                format!("Not available: {reason}. Turn it off and on to try again.")
            }
        }
    }
}
