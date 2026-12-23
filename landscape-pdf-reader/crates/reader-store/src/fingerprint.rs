//! Recognizes a PDF by its content. Files are only opened for reading.

use std::fs::{self, File, Metadata};
use std::io::{self, Read};
use std::os::unix::fs::MetadataExt;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, SystemTime};

use sha2::{Digest, Sha256};

/// SHA-256 of the whole file.
pub type Hash = [u8; 32];

/// Tells an unchanged file without reading it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Stamp {
    pub size: i64,
    /// Nanoseconds since 1970.
    pub mtime: i64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Fingerprint {
    pub hash: Hash,
    /// None if the file changed so recently that another change could leave the
    /// same time.
    pub stamp: Option<Stamp>,
}

const ATTEMPTS: usize = 3;
/// The coarsest file time in use is the two seconds of FAT.
const SETTLED: Duration = Duration::from_secs(3);

fn stamp(file: &Metadata) -> Stamp {
    Stamp {
        size: file.size() as i64,
        mtime: file
            .mtime()
            .saturating_mul(1_000_000_000)
            .saturating_add(file.mtime_nsec()),
    }
}

fn identity(file: &Metadata) -> (u64, u64, Stamp, i64, i64) {
    let changed = (file.ctime(), file.ctime_nsec());
    (file.dev(), file.ino(), stamp(file), changed.0, changed.1)
}

/// `known` is what the store recorded for this path.
pub fn recognize(
    path: &Path,
    known: Option<Fingerprint>,
    cancel: &AtomicBool,
) -> io::Result<Fingerprint> {
    for _ in 0..ATTEMPTS {
        // Opening a pipe would wait for a writer.
        if !fs::metadata(path)?.is_file() {
            return Err(io::Error::other("this is not a regular file"));
        }
        let started = SystemTime::now();
        let file = File::open(path)?;
        let before = file.metadata()?;
        if let Some(known) = known
            && known.stamp == Some(stamp(&before))
        {
            return Ok(known);
        }
        // The limit ends the reading of a file that grows.
        let hash = hash(file.take(before.len()), cancel)?;
        if identity(&before) == identity(&fs::metadata(path)?) {
            let age = started.duration_since(before.modified()?);
            let settled = age.is_ok_and(|age| age >= SETTLED);
            return Ok(Fingerprint {
                hash,
                stamp: settled.then(|| stamp(&before)),
            });
        }
    }
    Err(io::Error::other("the file changes while it is read"))
}

fn hash(mut file: impl Read, cancel: &AtomicBool) -> io::Result<Hash> {
    let mut hasher = Sha256::new();
    let mut buffer = vec![0; 1 << 20];
    loop {
        if cancel.load(Ordering::Relaxed) {
            return Err(io::Error::other("the document was closed"));
        }
        match file.read(&mut buffer) {
            Ok(0) => return Ok(hasher.finalize().into()),
            Ok(read) => hasher.update(&buffer[..read]),
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => return Err(error),
        }
    }
}
