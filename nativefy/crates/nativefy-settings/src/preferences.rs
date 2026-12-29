use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{self, Write};
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::{Error, Store, create_private_dir};

const FILE_NAME: &str = "settings.toml";
const SCHEMA_VERSION: u32 = 1;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum Dialect {
    #[default]
    #[serde(rename = "en-US")]
    EnUs,
    #[serde(rename = "en-GB")]
    EnGb,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Theme {
    #[default]
    System,
    Light,
    Dark,
}

/// The letters of the document.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum FontFamily {
    #[default]
    Sans,
    Serif,
    Mono,
}

/// How the window and the document look.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, default)]
pub struct View {
    /// Of the whole window, in percent.
    pub zoom: u32,
    pub font: FontFamily,
    pub font_size: u32,
    /// In percent of the font size.
    pub line_spacing: u32,
    /// Lines may also break inside a word.
    pub break_words: bool,
    pub line_numbers: bool,
}

impl Default for View {
    fn default() -> Self {
        Self {
            zoom: 100,
            font: FontFamily::default(),
            font_size: 16,
            line_spacing: 130,
            break_words: false,
            line_numbers: false,
        }
    }
}

impl View {
    /// A file edited by hand must not make the window unusable.
    fn bounded(self) -> Self {
        Self {
            zoom: self.zoom.clamp(50, 300),
            font_size: self.font_size.clamp(8, 48),
            line_spacing: self.line_spacing.clamp(100, 300),
            ..self
        }
    }
}

/// Which findings are shown.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Rigor {
    Conservative,
    #[default]
    Balanced,
    Strict,
}

/// When an unused analyzer gives its memory back.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum Release {
    /// After each check.
    AtOnce,
    OneMinute,
    #[default]
    FiveMinutes,
    Never,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Preferences {
    pub dialect: Dialect,
    pub theme: Theme,
    pub analysis_delay_ms: u32,
    pub reopen_last_file: bool,
    /// Blocks all network access.
    pub strict_offline: bool,
    /// Keeps content-free counts in memory.
    pub diagnostics: bool,
    /// Asks the desktop for the global shortcut at each start.
    pub global_shortcut: bool,
    /// Closing the window keeps the program in the tray.
    pub keep_running: bool,
    /// Checks less often.
    pub power_saving: bool,
    pub release: Release,
    pub rigor: Rigor,
    /// IDs of the rules the user turned off.
    pub disabled_rules: Vec<String>,
    /// Programs whose selection is never read.
    pub excluded_apps: Vec<String>,
    /// Pairs of a literal text and what replaces it.
    pub substitutions: Vec<(String, String)>,
    /// Applies the substitutions while the user types.
    pub autocorrect: bool,
    pub view: View,
    /// Command IDs with the keys the user chose.
    pub keys: BTreeMap<String, String>,
}

impl Default for Preferences {
    fn default() -> Self {
        Self {
            dialect: Dialect::default(),
            theme: Theme::default(),
            analysis_delay_ms: 400,
            reopen_last_file: false,
            strict_offline: true,
            diagnostics: true,
            global_shortcut: false,
            keep_running: true,
            power_saving: false,
            release: Release::default(),
            rigor: Rigor::default(),
            disabled_rules: Vec::new(),
            excluded_apps: Vec::new(),
            substitutions: Vec::new(),
            autocorrect: false,
            view: View::default(),
            keys: BTreeMap::new(),
        }
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct FileFormat {
    schema_version: u32,
    #[serde(default)]
    dialect: Dialect,
    #[serde(default)]
    theme: Theme,
    #[serde(default = "default_delay")]
    analysis_delay_ms: u32,
    #[serde(default)]
    reopen_last_file: bool,
    // Written only when off, so that 0.1.0 still reads an untouched choice.
    #[serde(default = "on", skip_serializing_if = "is_on")]
    strict_offline: bool,
    #[serde(default = "on", skip_serializing_if = "is_on")]
    diagnostics: bool,
    // Written only when on, for the same reason.
    #[serde(default, skip_serializing_if = "is_off")]
    global_shortcut: bool,
    // Written only when changed, so that 0.1.0 still reads the rest.
    #[serde(default = "on", skip_serializing_if = "is_on")]
    keep_running: bool,
    #[serde(default, skip_serializing_if = "is_off")]
    power_saving: bool,
    #[serde(default, skip_serializing_if = "is_default")]
    release: Release,
    #[serde(default, skip_serializing_if = "is_default")]
    rigor: Rigor,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    disabled_rules: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    excluded_apps: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    substitutions: Vec<(String, String)>,
    #[serde(default, skip_serializing_if = "is_off")]
    autocorrect: bool,
    last_file: Option<String>,
    // Tables come last in TOML.
    #[serde(default, skip_serializing_if = "is_default")]
    view: View,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    keys: BTreeMap<String, String>,
}

fn on() -> bool {
    true
}

fn is_default<T: Default + PartialEq>(value: &T) -> bool {
    *value == T::default()
}

fn is_off(value: &bool) -> bool {
    !*value
}

fn is_on(value: &bool) -> bool {
    *value
}

fn default_delay() -> u32 {
    Preferences::default().analysis_delay_ms
}

pub struct PreferencesStore {
    path: PathBuf,
    preferences: Preferences,
    last_file: Option<String>,
    problem: Option<Error>,
}

impl PreferencesStore {
    /// Never fails and never writes. A missing file gives the defaults.
    pub fn open(config_dir: &Path) -> Self {
        let mut store = Self {
            path: config_dir.join(FILE_NAME),
            preferences: Preferences::default(),
            last_file: None,
            problem: None,
        };
        match read(&store.path) {
            Ok(Some(file)) => {
                store.preferences = Preferences {
                    dialect: file.dialect,
                    theme: file.theme,
                    analysis_delay_ms: file.analysis_delay_ms,
                    reopen_last_file: file.reopen_last_file,
                    strict_offline: file.strict_offline,
                    diagnostics: file.diagnostics,
                    global_shortcut: file.global_shortcut,
                    keep_running: file.keep_running,
                    power_saving: file.power_saving,
                    release: file.release,
                    rigor: file.rigor,
                    disabled_rules: file.disabled_rules,
                    excluded_apps: file.excluded_apps,
                    substitutions: file.substitutions,
                    autocorrect: file.autocorrect,
                    view: file.view.bounded(),
                    keys: file.keys,
                };
                store.last_file = file.last_file.filter(|_| file.reopen_last_file);
            }
            Ok(None) => {}
            Err(problem) => store.problem = Some(problem),
        }
        store
    }

    pub fn preferences(&self) -> &Preferences {
        &self.preferences
    }

    /// Why saving is disabled, if it is.
    pub fn problem(&self) -> Option<Error> {
        self.problem
    }

    /// Opting out of reopening also erases the stored path.
    pub fn save(&mut self, preferences: Preferences) -> Result<(), Error> {
        let last_file = self
            .last_file
            .clone()
            .filter(|_| preferences.reopen_last_file);
        self.write(preferences, last_file)
    }

    /// Call after a document save. Does nothing unless the user opted in.
    pub fn record_saved_path(&mut self, path: &Path) -> Result<(), Error> {
        if !self.preferences.reopen_last_file {
            return Ok(());
        }
        let text = path.to_str().filter(|_| path.is_absolute());
        // A path that cannot be stored must not leave an older one behind.
        self.write(self.preferences.clone(), text.map(str::to_owned))?;
        text.map(drop).ok_or(Error::PathNotStorable)
    }

    /// Call once at startup. A missing file is reported once, then forgotten.
    pub fn file_to_reopen(&mut self) -> Result<Option<PathBuf>, Error> {
        let Some(path) = self.last_file.as_ref().map(PathBuf::from) else {
            return Ok(None);
        };
        if path.is_file() {
            return Ok(Some(path));
        }
        // If this write fails, the next start reports the file again.
        let _ = self.write(self.preferences.clone(), None);
        self.last_file = None;
        Err(Error::LastFileMissing)
    }

    fn write(&mut self, preferences: Preferences, last_file: Option<String>) -> Result<(), Error> {
        if let Some(problem) = self.problem {
            return Err(problem);
        }
        let file = FileFormat {
            schema_version: SCHEMA_VERSION,
            dialect: preferences.dialect,
            theme: preferences.theme,
            analysis_delay_ms: preferences.analysis_delay_ms,
            reopen_last_file: preferences.reopen_last_file,
            strict_offline: preferences.strict_offline,
            diagnostics: preferences.diagnostics,
            global_shortcut: preferences.global_shortcut,
            keep_running: preferences.keep_running,
            power_saving: preferences.power_saving,
            release: preferences.release,
            rigor: preferences.rigor,
            disabled_rules: preferences.disabled_rules.clone(),
            excluded_apps: preferences.excluded_apps.clone(),
            substitutions: preferences.substitutions.clone(),
            autocorrect: preferences.autocorrect,
            last_file: last_file.clone(),
            view: preferences.view,
            keys: preferences.keys.clone(),
        };
        let text = toml::to_string(&file).expect("preferences always serialize");
        replace(&self.path, text.as_bytes())
            .map_err(|error| Error::Io(Store::Preferences, error.kind()))?;
        self.preferences = preferences;
        self.last_file = last_file;
        Ok(())
    }
}

fn read(path: &Path) -> Result<Option<FileFormat>, Error> {
    let corrupt = Error::Corrupt(Store::Preferences);
    let text = match fs::read_to_string(path) {
        Ok(text) => text,
        Err(error) => {
            return match error.kind() {
                io::ErrorKind::NotFound => Ok(None),
                io::ErrorKind::InvalidData => Err(corrupt),
                kind => Err(Error::Io(Store::Preferences, kind)),
            };
        }
    };
    // Parser errors quote the file, so they are dropped here.
    let table: toml::Table = text.parse().map_err(|_| corrupt)?;
    match table
        .get("schema_version")
        .and_then(toml::Value::as_integer)
    {
        Some(version) if version > i64::from(SCHEMA_VERSION) => {
            Err(Error::NewerSchema(Store::Preferences))
        }
        Some(version) if version == i64::from(SCHEMA_VERSION) => {
            table.try_into().map(Some).map_err(|_| corrupt)
        }
        _ => Err(corrupt),
    }
}

/// Atomic replacement through a sibling temporary file, readable by the user only.
/// A link to a file stays, and the file behind it is replaced.
fn replace(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let dir = path.parent().expect("the file name was joined to a folder");
    create_private_dir(dir)?;
    let real = path.canonicalize().unwrap_or_else(|_| path.to_owned());
    let dir = real.parent().expect("a file has a folder");
    let mut temporary = tempfile::NamedTempFile::new_in(dir)?;
    temporary.write_all(bytes)?;
    temporary.as_file().sync_all()?;
    temporary.persist(&real)?;
    // The rename is done. A failed folder sync must not report a failed save.
    let _ = File::open(dir).and_then(|dir| dir.sync_all());
    Ok(())
}
