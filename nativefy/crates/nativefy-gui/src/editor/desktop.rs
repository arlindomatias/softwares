//! The global shortcut and requests from later launches.

use iced::Task;
use nativefy_platform::{Event, Platform, Reason, ShortcutState};
use nativefy_settings::Preferences;

use super::{Editor, Message};

impl Editor {
    /// Call once at the start. Asks for the shortcut only if the user chose it.
    pub fn connect(&mut self, platform: Platform) {
        if self.settings.global_shortcut {
            platform.bind_shortcut();
        }
        self.platform = Some(platform);
    }

    pub(super) fn desktop(&mut self, event: Event) -> Task<Message> {
        match event {
            Event::Activated { .. } if self.settings.global_shortcut => self.check_selection(),
            Event::Activated { .. } => Task::none(),
            Event::ShowRequested { .. } => self.raise(self.title()),
            Event::OpenRequested { path, .. } => {
                let before = self.title();
                let open = self.apply(Message::OpenFile(path));
                Task::batch([self.raise(before), open])
            }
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

    /// What the settings panel says about the shortcut.
    pub(super) fn shortcut_line(&self) -> String {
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
