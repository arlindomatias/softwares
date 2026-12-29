//! Preferences and personal terms. No GUI, language analysis or manuscript text.
//!
//! A store with a problem stays usable and never changes the file behind it.
//! Errors carry no document paths and no user terms.

mod preferences;
mod terms;

use std::ffi::OsString;
use std::fmt;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

pub use preferences::{
    Dialect, FontFamily, Preferences, PreferencesStore, Release, Rigor, Theme, View,
};
pub use terms::TermStore;

/// The two Nativefy folders.
pub struct Dirs {
    pub config: PathBuf,
    pub data: PathBuf,
}

impl Dirs {
    /// XDG folders of the current user.
    pub fn from_env() -> Result<Self, Error> {
        Self::from_vars(|name| std::env::var_os(name))
    }

    fn from_vars(var: impl Fn(&str) -> Option<OsString>) -> Result<Self, Error> {
        // The XDG specification says to ignore relative values.
        let absolute = |name| var(name).map(PathBuf::from).filter(|p| p.is_absolute());
        let base = |name, fallback| {
            absolute(name)
                .or_else(|| absolute("HOME").map(|home| home.join(fallback)))
                .map(|dir| dir.join("nativefy"))
                .ok_or(Error::NoHome)
        };
        Ok(Self {
            config: base("XDG_CONFIG_HOME", ".config")?,
            data: base("XDG_DATA_HOME", ".local/share")?,
        })
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Store {
    Preferences,
    Terms,
}

impl Store {
    fn description(self) -> &'static str {
        match self {
            Store::Preferences => "settings.toml in the Nativefy configuration folder",
            Store::Terms => "user.db in the Nativefy data folder",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    /// Damaged, or not written by Nativefy.
    Corrupt(Store),
    /// Written by a later Nativefy.
    NewerSchema(Store),
    MigrationFailed,
    Io(Store, io::ErrorKind),
    Database,
    /// Empty, or has control characters.
    InvalidTerm,
    /// The path is relative or not valid UTF-8.
    PathNotStorable,
    LastFileMissing,
    /// Neither the XDG variables nor HOME give an absolute folder.
    NoHome,
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match *self {
            Error::Corrupt(store) => write!(
                f,
                "A settings file is damaged and was not changed. Close Nativefy. Move {} \
                 to a safe place and keep it. Then start Nativefy again.",
                store.description()
            ),
            Error::NewerSchema(store) => write!(
                f,
                "A newer Nativefy wrote {}. It was not changed. Update Nativefy to edit it.",
                store.description()
            ),
            Error::MigrationFailed => write!(
                f,
                "The personal dictionary could not be upgraded. Your data is unchanged. \
                 Keep a copy of {}. Check free space and permissions, then restart.",
                Store::Terms.description()
            ),
            Error::Io(store, kind) => write!(
                f,
                "Cannot access {}: {kind}. Check permissions and free space, then restart.",
                store.description()
            ),
            Error::Database => write!(
                f,
                "The personal dictionary could not be accessed. Restart Nativefy and retry."
            ),
            Error::InvalidTerm => write!(f, "A term must be visible text on one line."),
            Error::PathNotStorable => write!(f, "This file location cannot be remembered."),
            Error::LastFileMissing => write!(f, "The last saved file is no longer available."),
            Error::NoHome => write!(f, "No home folder was found. Set HOME and restart."),
        }
    }
}

impl std::error::Error for Error {}

/// Creates missing folders for the user only.
fn create_private_dir(dir: &Path) -> io::Result<()> {
    let mut builder = fs::DirBuilder::new();
    builder.recursive(true);
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(dir)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn dirs(vars: &[(&str, &str)]) -> Result<Dirs, Error> {
        Dirs::from_vars(|name| {
            vars.iter()
                .find(|(key, _)| *key == name)
                .map(|(_, value)| value.into())
        })
    }

    #[test]
    fn xdg_variables_override_home() {
        let found = dirs(&[("HOME", "/h"), ("XDG_CONFIG_HOME", "/c")]).unwrap();
        assert_eq!(found.config, Path::new("/c/nativefy"));
        assert_eq!(found.data, Path::new("/h/.local/share/nativefy"));
    }

    #[test]
    fn relative_values_are_ignored() {
        let found = dirs(&[("HOME", "/h"), ("XDG_DATA_HOME", "rel")]).unwrap();
        assert_eq!(found.data, Path::new("/h/.local/share/nativefy"));
        assert_eq!(dirs(&[("HOME", "rel")]).err(), Some(Error::NoHome));
    }
}
