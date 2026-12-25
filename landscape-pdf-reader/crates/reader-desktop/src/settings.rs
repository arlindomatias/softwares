//! What the user chose under Settings. It is kept in the configuration folder.

use std::fs;
use std::ops::RangeInclusive;
use std::path::PathBuf;
use std::sync::mpsc::{Sender, channel};
use std::thread;

use reader_core::workspace::Effect;
use serde::{Deserialize, Serialize};

use crate::state::State;

pub const ARROW_BOOST: RangeInclusive<u32> = 1..=20;
pub const WHEEL_SPEED: RangeInclusive<f32> = 0.25..=5.0;

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    /// How many times farther an arrow scrolls with Shift.
    pub arrow_boost: u32,
    /// Multiplies the distance of a mouse wheel. A touchpad keeps its own.
    pub wheel_speed: f32,
    pub scroll_bar: bool,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            arrow_boost: 5,
            wheel_speed: 1.0,
            scroll_bar: false,
        }
    }
}

impl Settings {
    /// The file can be damaged or edited.
    fn limited(self) -> Self {
        Self {
            arrow_boost: (self.arrow_boost).clamp(*ARROW_BOOST.start(), *ARROW_BOOST.end()),
            wheel_speed: (self.wheel_speed).clamp(*WHEEL_SPEED.start(), *WHEEL_SPEED.end()),
            ..self
        }
    }
}

impl State {
    /// Reads the settings and keeps later changes there.
    pub fn keep_settings(&mut self, path: PathBuf) {
        let text = fs::read_to_string(&path).unwrap_or_default();
        let settings: Settings = serde_json::from_str(&text).unwrap_or_default();
        self.settings = settings.limited();
        self.settings_writer = Some(writer(path));
    }

    pub fn set_settings(&mut self, settings: Settings) -> Vec<Effect> {
        self.settings = settings.limited();
        if let (Some(writer), Ok(text)) = (
            &self.settings_writer,
            serde_json::to_string_pretty(&self.settings),
        ) {
            let _ = writer.send(text);
        }
        let viewers = self.workspace.viewers.keys().copied();
        let mut effects: Vec<_> = viewers.map(Effect::RepaintViewer).collect();
        effects.push(Effect::RepaintPanel);
        effects
    }
}

/// Writes each text to the file on its own thread.
pub fn writer(path: PathBuf) -> Sender<String> {
    let (writer, changes) = channel::<String>();
    thread::spawn(move || {
        for text in changes {
            let new = path.with_extension("new");
            let folder = path.parent().map_or(Ok(()), fs::create_dir_all);
            let written = folder.and_then(|()| fs::write(&new, text));
            if let Err(error) = written.and_then(|()| fs::rename(&new, &path)) {
                eprintln!("The settings were not saved: {error}");
            }
        }
    });
    writer
}
