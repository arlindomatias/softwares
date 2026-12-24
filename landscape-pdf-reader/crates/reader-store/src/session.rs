//! The file with the open documents. One running reader owns it.

use std::fs::{self, File, TryLockError};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, PoisonError};

use reader_core::session::Session;

use crate::private;

pub struct SessionFile {
    path: PathBuf,
    /// What the file holds, as far as this reader wrote it.
    saved: Mutex<Option<Session>>,
    /// The system releases the lock when the reader ends, also after a crash.
    _lock: File,
}

impl SessionFile {
    /// `None` when another reader owns the file.
    pub fn claim(path: PathBuf) -> io::Result<Option<Self>> {
        if let Some(folder) = path.parent() {
            private::folder(folder)?;
        }
        let lock = private::options()
            .write(true)
            .create(true)
            .truncate(false)
            .open(path.with_extension("lock"))?;
        match lock.try_lock() {
            Ok(()) => {}
            Err(TryLockError::WouldBlock) => return Ok(None),
            Err(TryLockError::Error(error)) => return Err(error),
        }
        Ok(Some(Self {
            path,
            saved: Mutex::new(None),
            _lock: lock,
        }))
    }

    /// A missing or damaged file is an empty session.
    pub fn load(&self) -> Session {
        let text = fs::read_to_string(&self.path).unwrap_or_default();
        serde_json::from_str(&text).unwrap_or_default()
    }

    /// Writes the session if it changed. `session` runs under the lock of the file,
    /// so an older one never replaces a newer one.
    pub fn save(&self, session: impl FnOnce() -> Session) -> io::Result<()> {
        let mut saved = self.saved.lock().unwrap_or_else(PoisonError::into_inner);
        let session = session();
        if saved.as_ref() == Some(&session) {
            return Ok(());
        }
        write(&self.path, &serde_json::to_vec_pretty(&session)?)?;
        *saved = Some(session);
        Ok(())
    }
}

/// A crash or a full disk leaves the old file whole.
fn write(path: &Path, content: &[u8]) -> io::Result<()> {
    let new = path.with_extension("new");
    let mut file = private::options()
        .write(true)
        .create(true)
        .truncate(true)
        .open(&new)?;
    file.write_all(content)?;
    file.sync_all()?;
    fs::rename(new, path)
}
