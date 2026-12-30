//! The installed packs. `state.toml` names the files in use and is replaced
//! in one step. A file that it does not name is a leftover.

use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::{Catalog, Entry, Error, Version};

const SCHEMA: u32 = 1;
const STATE: &str = "state.toml";

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
pub struct Installed {
    pub enabled: bool,
    pub current: Entry,
    /// Kept for going back.
    pub previous: Option<Entry>,
}

#[derive(Clone, Default, Deserialize, Serialize)]
struct State {
    schema: u32,
    /// The highest catalog accepted.
    serial: u64,
    #[serde(default)]
    packs: BTreeMap<String, Installed>,
}

#[derive(Deserialize)]
struct Schema {
    schema: u32,
}

/// One process at a time may change it.
pub struct Store {
    folder: PathBuf,
    app: Version,
    state: State,
    problem: Option<Error>,
}

impl Store {
    /// Opens `packs` in the data folder. Creates nothing. With a problem it
    /// shows no pack and refuses changes, and the bundled words still work.
    pub fn open(data: &Path, app: Version) -> Self {
        let folder = data.join("packs");
        let empty = State {
            schema: SCHEMA,
            ..State::default()
        };
        let (state, problem) = match read_state(&folder) {
            Ok(state) => (state.unwrap_or(empty), None),
            Err(problem) => (empty, Some(problem)),
        };
        Self {
            folder,
            app,
            state,
            problem,
        }
    }

    pub fn problem(&self) -> Option<Error> {
        self.problem
    }

    pub fn installed(&self) -> impl Iterator<Item = &Installed> {
        self.state.packs.values()
    }

    pub fn get(&self, id: &str) -> Option<&Installed> {
        self.state.packs.get(id)
    }

    /// Remembers the catalog as the newest. Refuses an older one.
    pub fn accept(&mut self, catalog: &Catalog) -> Result<(), Error> {
        if catalog.serial < self.state.serial {
            return Err(Error::OldCatalog);
        }
        if catalog.serial == self.state.serial {
            return self.problem.map_or(Ok(()), Err);
        }
        self.change(|state| {
            state.serial = catalog.serial;
            Ok(())
        })
    }

    /// Installs or updates. `entry` must come from a verified catalog. The
    /// version in use stays until the new one is complete on disk.
    pub fn install(&mut self, entry: &Entry, bytes: Vec<u8>) -> Result<(), Error> {
        if let Some(problem) = self.problem {
            return Err(problem);
        }
        if !entry.sound() || !entry.compatible(self.app) {
            return Err(Error::Incompatible);
        }
        let old = self.get(&entry.id);
        if old.is_some_and(|old| old.current.version > entry.version) {
            return Err(Error::Older);
        }
        let text = entry.words(bytes)?;
        let path = self.path(entry);
        create_private(path.parent().expect("a pack has a folder"))?;
        replace(&path, text.as_bytes())?;
        self.change(|state| {
            let old = state.packs.remove(&entry.id);
            let enabled = old.as_ref().is_none_or(|old| old.enabled);
            let previous = old.and_then(|old| {
                // A repair of the same version keeps the one before it.
                if old.current.version == entry.version {
                    old.previous
                } else {
                    Some(old.current)
                }
            });
            let pack = Installed {
                enabled,
                current: entry.clone(),
                previous,
            };
            state.packs.insert(entry.id.clone(), pack);
            Ok(())
        })
    }

    /// Swaps the current and the earlier version, once that one still loads.
    pub fn roll_back(&mut self, id: &str) -> Result<(), Error> {
        let pack = self.get(id).ok_or(Error::NotInstalled)?;
        let previous = pack.previous.clone().ok_or(Error::NoPrevious)?;
        self.read(&previous)?;
        self.change(|state| {
            let pack = state.packs.get_mut(id).ok_or(Error::NotInstalled)?;
            pack.previous = Some(std::mem::replace(&mut pack.current, previous));
            Ok(())
        })
    }

    pub fn set_enabled(&mut self, id: &str, enabled: bool) -> Result<(), Error> {
        self.change(|state| {
            let pack = state.packs.get_mut(id).ok_or(Error::NotInstalled)?;
            pack.enabled = enabled;
            Ok(())
        })
    }

    pub fn remove(&mut self, id: &str) -> Result<(), Error> {
        self.change(|state| {
            let removed = state.packs.remove(id);
            removed.map(|_| ()).ok_or(Error::NotInstalled)
        })
    }

    /// The words of an enabled pack, one per line. Checked again each time.
    pub fn load(&self, id: &str) -> Result<String, Error> {
        match self.get(id) {
            Some(pack) if pack.enabled => self.read(&pack.current),
            _ => Err(Error::NotInstalled),
        }
    }

    fn read(&self, entry: &Entry) -> Result<String, Error> {
        if !entry.compatible(self.app) {
            return Err(Error::Incompatible);
        }
        let mut bytes = Vec::new();
        // One byte more shows a file that grew.
        File::open(self.path(entry))?
            .take(entry.size + 1)
            .read_to_end(&mut bytes)?;
        entry.words(bytes)
    }

    fn path(&self, entry: &Entry) -> PathBuf {
        self.folder
            .join(&entry.id)
            .join(format!("{}.words", entry.version))
    }

    fn change(&mut self, edit: impl FnOnce(&mut State) -> Result<(), Error>) -> Result<(), Error> {
        if let Some(problem) = self.problem {
            return Err(problem);
        }
        let mut state = self.state.clone();
        edit(&mut state)?;
        let text = toml::to_string(&state).expect("the state always serializes");
        create_private(&self.folder)?;
        replace(&self.folder.join(STATE), text.as_bytes())?;
        self.state = state;
        self.clean();
        Ok(())
    }

    /// Deletes pack files out of use. A failure only leaves them there.
    fn clean(&self) {
        let used: Vec<PathBuf> = self
            .installed()
            .flat_map(|pack| [Some(&pack.current), pack.previous.as_ref()])
            .flatten()
            .map(|entry| self.path(entry))
            .collect();
        for folder in children(&self.folder) {
            // Not through a link, which could lead anywhere.
            if !folder.symlink_metadata().is_ok_and(|data| data.is_dir()) {
                continue;
            }
            for file in children(&folder) {
                if file.extension().is_some_and(|e| e == "words") && !used.contains(&file) {
                    _ = fs::remove_file(file);
                }
            }
            // Fails while it has files.
            _ = fs::remove_dir(folder);
        }
    }
}

fn children(folder: &Path) -> Vec<PathBuf> {
    fs::read_dir(folder)
        .into_iter()
        .flatten()
        .filter_map(|entry| Some(entry.ok()?.path()))
        .collect()
}

/// `None` if no pack was ever installed.
fn read_state(folder: &Path) -> Result<Option<State>, Error> {
    let text = match fs::read_to_string(folder.join(STATE)) {
        Ok(text) => text,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(error) if error.kind() == io::ErrorKind::InvalidData => {
            return Err(Error::StateDamaged);
        }
        Err(error) => return Err(error.into()),
    };
    let Schema { schema } = toml::from_str(&text).map_err(|_| Error::StateDamaged)?;
    if schema > SCHEMA {
        return Err(Error::StateNewer);
    }
    let state: State = toml::from_str(&text).map_err(|_| Error::StateDamaged)?;
    let sound = state.packs.iter().all(|(id, pack)| {
        [Some(&pack.current), pack.previous.as_ref()]
            .into_iter()
            .flatten()
            .all(|entry| entry.sound() && entry.id == *id)
    });
    if sound {
        Ok(Some(state))
    } else {
        Err(Error::StateDamaged)
    }
}

fn create_private(folder: &Path) -> io::Result<()> {
    let mut builder = fs::DirBuilder::new();
    builder.recursive(true);
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(folder)
}

/// The old file or the whole new one, also after a crash.
fn replace(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let folder = path.parent().expect("a file has a folder");
    let mut temporary = tempfile::NamedTempFile::new_in(folder)?;
    temporary.write_all(bytes)?;
    temporary.as_file().sync_all()?;
    temporary.persist(path)?;
    // The rename is done. A failed folder sync must not report a failure.
    _ = File::open(folder).and_then(|folder| folder.sync_all());
    Ok(())
}
