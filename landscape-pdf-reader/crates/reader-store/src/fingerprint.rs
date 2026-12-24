//! Recognizes a PDF by its content. Files are only opened for reading.

use std::fs::{self, File, Metadata};
use std::io::{self, Read};
#[cfg(unix)]
use std::os::unix::fs::MetadataExt;
#[cfg(windows)]
use std::os::windows::fs::MetadataExt;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, SystemTime};

use reader_core::protocol::FileId;
use sha2::{Digest, Sha256};

/// SHA-256 of the whole file.
pub type Hash = [u8; 32];

/// Tells an unchanged file without reading it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Stamp {
    pub size: i64,
    /// Nanoseconds since 1970.
    pub mtime: i64,
    /// The same for `ctime`, which programs cannot set.
    pub changed: i64,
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

#[cfg(unix)]
fn nanoseconds(seconds: i64, rest: i64) -> i64 {
    seconds.saturating_mul(1_000_000_000).saturating_add(rest)
}

#[cfg(unix)]
pub fn stamp(file: &Metadata) -> Stamp {
    Stamp {
        size: file.size() as i64,
        mtime: nanoseconds(file.mtime(), file.mtime_nsec()),
        changed: nanoseconds(file.ctime(), file.ctime_nsec()),
    }
}

#[cfg(unix)]
pub fn file_id(file: &File) -> io::Result<FileId> {
    Ok(metadata_id(&file.metadata()?))
}

#[cfg(unix)]
fn metadata_id(file: &Metadata) -> FileId {
    FileId {
        device: file.dev(),
        inode: file.ino(),
        size: file.size(),
        mtime: nanoseconds(file.mtime(), file.mtime_nsec()),
    }
}

#[cfg(windows)]
pub fn stamp(file: &Metadata) -> Stamp {
    let written = file.last_write_time() as i64;
    Stamp {
        size: file.file_size() as i64,
        mtime: written,
        changed: written,
    }
}

/// The PDF worker makes the same one in `documents.rs`.
#[cfg(windows)]
pub fn file_id(file: &File) -> io::Result<FileId> {
    let file = winapi_util::file::information(file)?;
    Ok(FileId {
        device: file.volume_serial_number(),
        inode: file.file_index(),
        size: file.file_size(),
        mtime: file.last_write_time().unwrap_or(0) as i64,
    })
}

/// The file at a path. Opening a pipe would wait, so Unix does not open it.
#[cfg(unix)]
pub fn file_id_at(path: &Path) -> io::Result<FileId> {
    Ok(metadata_id(&fs::metadata(path)?))
}

#[cfg(windows)]
pub fn file_id_at(path: &Path) -> io::Result<FileId> {
    file_id(&File::open(path)?)
}

/// `shown` is the file that the reader sees, and `known` is what the store
/// recorded for this path.
pub fn recognize(
    path: &Path,
    shown: FileId,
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
        if file_id(&file)? != shown {
            return Err(io::Error::other(
                "the file changed after it was opened. Close it and open it again",
            ));
        }
        if let Some(known) = known
            && known.stamp == Some(stamp(&before))
        {
            return Ok(known);
        }
        // The limit ends the reading of a file that grows.
        let hash = hash(file.take(before.len()), cancel)?;
        let after = fs::metadata(path)?;
        if (shown, stamp(&before)) == (file_id_at(path)?, stamp(&after)) {
            // Rust gives no `ctime` on Windows, so a file is always read there.
            if cfg!(windows) {
                return Ok(Fingerprint { hash, stamp: None });
            }
            let last = stamp(&before).mtime.max(stamp(&before).changed);
            let last = Duration::from_nanos(u64::try_from(last).unwrap_or(0));
            let age = started.duration_since(SystemTime::UNIX_EPOCH + last);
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
