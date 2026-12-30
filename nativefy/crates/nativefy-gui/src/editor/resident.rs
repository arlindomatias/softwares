//! The program without its window: tray, close, quit and reopening.
//! See docs/ARCHITECTURE.md.

use iced::widget::{Space, button, operation, text};
use iced::{Element, Task, window};
use nativefy_core::IDENTITY;
use nativefy_platform::TrayState;
use nativefy_settings::Preferences;

use super::keys::Command;
use super::quick::Ask;
use super::{EDITOR_ID, Editor, Message, Pending, Prompt};
use crate::logo;

fn window_settings() -> window::Settings {
    let mut settings = window::Settings {
        // Unsaved work is checked first.
        exit_on_close_request: false,
        // X11 uses this. Wayland takes the icon from the desktop file.
        icon: logo::icon(),
        ..window::Settings::default()
    };
    #[cfg(target_os = "linux")]
    {
        settings.platform_specific.application_id = IDENTITY.id.to_owned();
    }
    settings
}

impl Editor {
    /// Opens the first window.
    pub fn open_window(&mut self) -> Task<Message> {
        let (id, open) = window::open(window_settings());
        self.window = Some(id);
        open.discard()
    }

    /// Closing the window leaves the program running.
    fn stays(&self) -> bool {
        self.settings.keep_running && self.reachable
    }

    fn unsaved(&self) -> bool {
        self.dirty() || self.quick_dirty()
    }

    /// GNOME closes no window at a logout. It asks if a program objects.
    /// Call after every update.
    pub(super) fn guard_logout(&mut self) {
        if !self.unsaved() {
            self.hold = None;
        } else if self.hold.is_none()
            && let Some(platform) = &self.platform
        {
            self.hold = Some(platform.hold_logout("There is unsaved text."));
        }
    }

    pub(super) fn tray_state(&self) -> TrayState {
        TrayState {
            british: self.settings.dialect == nativefy_settings::Dialect::EnGb,
            shortcut_on: self.settings.global_shortcut,
            shortcut_paused: self.shortcut_paused,
            unsaved: self.unsaved(),
        }
    }

    /// Shows or removes the icon, as the settings say.
    pub(super) fn place_tray(&mut self) {
        self.tray_shown = false;
        self.told = self.tray_state();
        self.tray = match &self.platform {
            Some(platform) if self.stays() => Some(platform.show_tray(logo::tray(), self.told)),
            _ => None,
        };
    }

    /// Call after every update.
    pub(super) fn tell_tray(&mut self) {
        let Some(tray) = &self.tray else { return };
        let now = self.tray_state();
        if now != self.told {
            tray.update(now);
            self.told = now;
        }
    }

    pub(super) fn toggle_keep_running(&mut self) {
        self.store(Preferences {
            keep_running: !self.settings.keep_running,
            ..self.settings.clone()
        });
        self.place_tray();
    }

    /// What the settings panel says about closing.
    pub(super) fn closing_line(&self) -> &'static str {
        match (self.settings.keep_running, self.reachable, self.tray_shown) {
            (false, ..) => "Closing the window quits.",
            (true, false, _) => "Closing quits. There is no session bus to reach Nativefy again.",
            (true, true, true) => {
                "The tray icon or a new launch opens the window again. \
                 With unsaved text it is only minimized."
            }
            (true, true, false) => "No tray was found. Closing minimizes the window.",
        }
    }

    /// The prompt of a closing window is open and can be answered.
    fn asked_to_close(&self) -> bool {
        if self.quick.shown {
            self.quick.ask == Some(Ask::Close)
        } else {
            self.prompt == Some(Prompt::Unsaved(Pending::Close))
        }
    }

    /// Closes the window or quits, once no work can get lost.
    pub(super) fn leave(&mut self, pending: Pending) -> Task<Message> {
        // Closing twice keeps the unsaved text in memory.
        if pending == Pending::Close && self.stays() && self.asked_to_close() {
            return self.hide();
        }
        let work = if self.quick_dirty() {
            self.ask_to_close(&pending);
            Task::none()
        } else if pending == Pending::Quit || !matches!(self.prompt, Some(Prompt::Unsaved(_))) {
            self.prompt = None;
            self.guard(pending.clone())
        } else {
            Task::none()
        };
        if self.focused || !self.asks() {
            return work;
        }
        let title = self.title();
        let raise = if pending == Pending::Quit {
            self.raise(title)
        } else {
            // Plasma closes every window at a logout and waits for them. A
            // new window in place of this one would let the logout go on.
            self.raise_same(title)
        };
        Task::batch([work, raise])
    }

    pub(super) fn asks(&self) -> bool {
        self.prompt.is_some() || self.quick.ask.is_some()
    }

    /// The window is allowed to close.
    pub(super) fn close(&mut self) -> Task<Message> {
        if self.stays() {
            self.hide()
        } else {
            iced::exit()
        }
    }

    /// Drops the unsaved changes of the editor, since the program goes on.
    pub(super) fn revert(&mut self) {
        if !self.stays() {
            return;
        }
        match self.saved.clone() {
            Some(saved) => {
                let (word, regions) = (self.word.take(), self.saved_regions.take());
                self.replace(saved.text());
                self.word = word;
                self.main_mut().regions.clone_from(&regions);
                self.saved_regions = regions;
            }
            // After a failed save the text on disk is unknown.
            None => {
                self.replace("");
                self.file = None;
                self.bom = false;
            }
        }
    }

    /// Without a tray the window is only minimized, so it stays reachable.
    /// With unsaved text too, so a logout on Plasma finds a window to close.
    pub(super) fn hide(&mut self) -> Task<Message> {
        self.prompt = None;
        self.quick.ask = None;
        self.quick.trip = None;
        self.notice = None;
        self.session.popup = false;
        self.worker.release();
        // A check that was dropped starts again with the next look at it.
        self.session.analysis.resume_view();
        if self.tray_shown && !self.unsaved() {
            return self.close_window();
        }
        self.minimized = true;
        self.focused = false;
        self.window
            .map_or_else(Task::none, |id| window::minimize(id, true))
    }

    pub(super) fn close_window(&mut self) -> Task<Message> {
        self.hidden = true;
        self.minimized = false;
        self.focused = false;
        self.find.current = None;
        self.session.pack();
        self.parked.pack();
        self.window.take().map_or_else(Task::none, window::close)
    }

    /// Opens a window for the program that runs without one.
    pub(super) fn show_window(&mut self) -> Task<Message> {
        if !self.hidden {
            return Task::none();
        }
        self.hidden = false;
        self.session.unpack();
        self.parked.unpack();
        self.session.analysis.resume_view();
        let (id, open) = window::open(window_settings());
        self.window = Some(id);
        Task::batch([
            open.map(|_| Message::WindowOpened),
            operation::focus(EDITOR_ID),
        ])
    }

    /// A dialog needs its window first.
    pub(super) fn raise_then(&mut self, message: Message) -> Task<Message> {
        let title = self.title();
        if self.hidden || self.minimized {
            self.next = Some(message);
            self.raise(title)
        } else {
            Task::batch([self.raise(title), self.apply(message)])
        }
    }

    pub(super) fn window_opened(&mut self) -> Task<Message> {
        // Plasma may keep a new window behind the active one.
        if !self.focused
            && let Some(platform) = &self.platform
        {
            platform.raise(vec![self.title()]);
        }
        let permitted = self.use_token().unwrap_or_else(Task::none);
        let next = self.next.take();
        Task::batch([
            permitted,
            operation::focus(EDITOR_ID),
            next.map_or_else(Task::none, |message| self.apply(message)),
        ])
    }

    /// A way to close without deciding about the text.
    pub(super) fn keep_button(&self, closing: bool) -> Element<'_, Message> {
        if closing && self.stays() {
            button(text(self.keys.hint("Keep for later", Command::Close)))
                .on_press(Message::CloseRequested)
                .into()
        } else {
            Space::new().into()
        }
    }
}
