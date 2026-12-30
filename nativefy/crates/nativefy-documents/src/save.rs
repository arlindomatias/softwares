//! The save protocol of docs/DOCUMENT_HANDLING.md.

use std::error::Error;
use std::ffi::OsString;
use std::fmt;
use std::fs::{self, File, Metadata, OpenOptions, Permissions};
use std::io::{self, Write};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use rustix::fs::{Access, Gid, XattrFlags};
use tempfile::{NamedTempFile, PersistError};

use crate::word::{MAX_WORD, Regions, Word, is_word};
use crate::{BOM, Disk, DocumentFile, MAX_BYTES, disk, is_fuse, open_regular, read_limited};

const TEMPORARY_MARK: &str = ".nativefy-tmp-";

/// Backups kept for each file.
const KEPT_BACKUPS: usize = 10;

/// Holds the modification time the backup was made with. A file without it,
/// or edited since, is not ours to delete.
const BACKUP_MARK: &str = "user.nativefy.backup";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SaveFailure {
    /// The file differs from the one that was opened or saved.
    Changed,
    Missing,
    /// A file appeared where none was.
    Appeared,
    /// A link now stands at the location.
    Link,
    BrokenLink,
    NotAFile,
    ReadOnly,
    /// The file that the text was imported from.
    Original,
    /// The name promises a format that plain text is not.
    Format,
    /// The name promises a format other than Word.
    NotWord,
    /// The change cannot be written into the Word file and checked.
    Unsafe,
    /// The file has more than one name.
    HardLinked,
    OtherOwner,
    TooLarge,
    Nul,
    /// The new file is in place but could not be flushed or read back.
    Unconfirmed,
    Temporary(io::ErrorKind),
    Backup(io::ErrorKind),
    Io(io::ErrorKind),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SaveError {
    pub failure: SaveFailure,
    /// A verified copy of the previous file, if one was already made.
    pub backup: Option<PathBuf>,
}

impl SaveError {
    /// The file on disk is not the one expected. Reload or Save As helps.
    pub fn is_conflict(&self) -> bool {
        matches!(
            self.failure,
            SaveFailure::Changed | SaveFailure::Missing | SaveFailure::Appeared | SaveFailure::Link
        )
    }
}

impl From<SaveFailure> for SaveError {
    fn from(failure: SaveFailure) -> Self {
        Self {
            failure,
            backup: None,
        }
    }
}

impl fmt::Display for SaveError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        use SaveFailure::*;
        match self.failure {
            Changed => f.write_str("Not saved. Another program changed the file."),
            Missing => f.write_str("Not saved. The file was moved or deleted."),
            Appeared => f.write_str("Not saved. A file appeared at that location."),
            Link => f.write_str("Not saved. The file was replaced by a link."),
            BrokenLink => f.write_str("Not saved. That link points to nothing."),
            NotAFile => f.write_str("Not saved. That location is not a regular file."),
            ReadOnly => f.write_str("Not saved. The file is read-only. Use Save As."),
            Original => f.write_str(
                "Not saved. This is the original of the imported text. Choose another name.",
            ),
            Format => f.write_str(
                "Not saved. This is plain text. Choose a name that ends in .txt or .md.",
            ),
            NotWord => {
                f.write_str("Not saved. This is a Word document. Choose a name that ends in .docx.")
            }
            Unsafe => f.write_str(
                "Not saved. The changes could not be written into the Word file safely. \
                 The file is unchanged. Copy your text to keep it.",
            ),
            HardLinked => f.write_str(
                "Not saved. The file has several names (hard links). Replacing it would \
                 split them. Use Save As with a new name.",
            ),
            OtherOwner => f.write_str(
                "Not saved. The file belongs to another user or group. Use Save As \
                 with a new name.",
            ),
            TooLarge => write!(
                f,
                "Not saved. The existing file is too large. Choose another name."
            ),
            Nul => f.write_str("Not saved. The text contains a NUL character."),
            Unconfirmed => f.write_str(
                "The file was written but could not be confirmed. Check it before closing.",
            ),
            Temporary(kind) => write!(
                f,
                "Not saved. Cannot write a temporary file beside it: {kind}. \
                 The file is unchanged."
            ),
            Backup(kind) => write!(
                f,
                "Not saved. Cannot make a backup: {kind}. The file is unchanged."
            ),
            Io(kind) => write!(f, "Not saved: {kind}. The file is unchanged."),
        }?;
        if let Some(backup) = &self.backup {
            write!(f, " The previous version is in {}.", backup.display())?;
        }
        Ok(())
    }
}

impl Error for SaveError {}

#[derive(Clone, Debug)]
pub struct Saved {
    /// What the document is bound to from now on.
    pub file: DocumentFile,
    /// The copy of the replaced file.
    pub backup: Option<PathBuf>,
    /// False if the file already held these bytes.
    pub written: bool,
}

/// Points between the protocol steps, where tests inject faults.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Step {
    Checked,
    Created,
    Written,
    Verified,
    BackedUp,
    Rechecked,
    Renamed,
    Flushed,
}

type Hook<'a> = &'a dyn Fn(Step) -> io::Result<()>;

impl DocumentFile {
    /// Replaces the file. Refuses if it changed on disk.
    pub fn save(&self, text: &str) -> Result<Saved, SaveError> {
        self.save_with(text, &|_| Ok(()))
    }

    pub(crate) fn save_with(&self, text: &str, hook: Hook) -> Result<Saved, SaveError> {
        let bytes = encoded(text, self.bom)?;
        write(
            &self.path,
            Some(&self.disk),
            self.bom,
            bytes,
            MAX_BYTES,
            hook,
        )
    }

    /// Replaces a Word file with `word` and the edited `text`.
    pub fn save_word(
        &self,
        word: &Word,
        text: &str,
        regions: &Regions,
    ) -> Result<Saved, SaveError> {
        let bytes = word.render(text, regions).ok_or(SaveFailure::Unsafe)?;
        write(
            &self.path,
            Some(&self.disk),
            false,
            bytes,
            MAX_WORD,
            &|_| Ok(()),
        )
    }
}

/// Writes to a chosen location. An existing file gets a backup first.
/// `current` is the file of the document, if it has one.
pub fn save_as(
    target: &Path,
    text: &str,
    bom: bool,
    current: Option<&DocumentFile>,
) -> Result<Saved, SaveError> {
    let target = resolve(target)?;
    if crate::is_package(&target) {
        return Err(SaveFailure::Format.into());
    }
    match current {
        // A removed file may be saved again where it was.
        Some(current) if current.path == target && target.symlink_metadata().is_ok() => {
            current.save(text)
        }
        _ => {
            let bytes = encoded(text, bom)?;
            write(&target, None, bom, bytes, MAX_BYTES, &|_| Ok(()))
        }
    }
}

/// Like `save_as`, for a Word document.
pub fn save_word_as(
    target: &Path,
    word: &Word,
    text: &str,
    regions: &Regions,
    current: &DocumentFile,
) -> Result<Saved, SaveError> {
    let target = resolve(target)?;
    if !is_word(&target) {
        return Err(SaveFailure::NotWord.into());
    }
    if current.path == target && target.symlink_metadata().is_ok() {
        return current.save_word(word, text, regions);
    }
    let bytes = word.render(text, regions).ok_or(SaveFailure::Unsafe)?;
    write(&target, None, false, bytes, MAX_WORD, &|_| Ok(()))
}

fn encoded(text: &str, bom: bool) -> Result<Arc<Vec<u8>>, SaveError> {
    if text.contains('\0') {
        return Err(SaveFailure::Nul.into());
    }
    let mut bytes = Vec::with_capacity(BOM.len() + text.len());
    if bom {
        bytes.extend_from_slice(BOM);
    }
    bytes.extend_from_slice(text.as_bytes());
    Ok(bytes.into())
}

/// Follows a link to the real file, so that the link itself survives.
pub(crate) fn resolve(target: &Path) -> Result<PathBuf, SaveError> {
    let io = |error: io::Error| SaveError::from(SaveFailure::Io(error.kind()));
    match target.symlink_metadata() {
        Ok(metadata) if metadata.is_symlink() => target
            .canonicalize()
            .map_err(|_| SaveFailure::BrokenLink.into()),
        _ => {
            let name = target.file_name().ok_or(SaveFailure::NotAFile)?;
            let folder = match target.parent() {
                Some(folder) if !folder.as_os_str().is_empty() => folder,
                _ => Path::new("."),
            };
            Ok(folder.canonicalize().map_err(io)?.join(name))
        }
    }
}

struct Existing {
    file: File,
    metadata: Metadata,
    disk: Disk,
}

fn inspect(path: &Path, limit: usize) -> Result<Option<Existing>, SaveError> {
    let io = |error: io::Error| SaveError::from(SaveFailure::Io(error.kind()));
    let metadata = match path.symlink_metadata() {
        Ok(metadata) => metadata,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(io(error)),
    };
    if metadata.is_symlink() {
        return Err(SaveFailure::Link.into());
    }
    if !metadata.is_file() {
        return Err(SaveFailure::NotAFile.into());
    }
    let (mut file, metadata) = open_regular(path).map_err(io)?;
    let bytes = read_limited(&mut file, limit).map_err(io)?;
    if bytes.len() > limit {
        return Err(SaveFailure::TooLarge.into());
    }
    let disk = disk(&file, &metadata, bytes.into());
    Ok(Some(Existing {
        file,
        metadata,
        disk,
    }))
}

fn write(
    path: &Path,
    expected: Option<&Disk>,
    bom: bool,
    bytes: Arc<Vec<u8>>,
    limit: usize,
    hook: Hook,
) -> Result<Saved, SaveError> {
    let folder = path.parent().ok_or(SaveFailure::NotAFile)?;
    let saved = |disk, backup, written| Saved {
        file: DocumentFile {
            path: path.to_owned(),
            bom,
            disk,
        },
        backup,
        written,
    };
    let io = |error: io::Error| SaveError::from(SaveFailure::Io(error.kind()));
    let temporary_error = |error: io::Error| SaveError::from(SaveFailure::Temporary(error.kind()));

    let found = inspect(path, limit)?;
    if let Some(existing) = &found
        && existing.disk.bytes == bytes
    {
        // Nothing to write. A previous save may have stopped before the flush.
        existing.file.sync_all().map_err(io)?;
        sync_folder(folder).map_err(io)?;
        return Ok(saved(existing.disk.clone(), None, false));
    }
    match (expected, &found) {
        (Some(_), None) => return Err(SaveFailure::Missing.into()),
        (Some(expected), Some(existing)) if *expected != existing.disk => {
            return Err(SaveFailure::Changed.into());
        }
        _ => {}
    }
    if let Some(existing) = &found {
        rustix::fs::access(path, Access::WRITE_OK).map_err(|error| match error {
            rustix::io::Errno::ACCESS | rustix::io::Errno::PERM | rustix::io::Errno::ROFS => {
                SaveError::from(SaveFailure::ReadOnly)
            }
            other => io(other.into()),
        })?;
        if existing.metadata.nlink() > 1 {
            return Err(SaveFailure::HardLinked.into());
        }
    }
    hook(Step::Checked).map_err(io)?;

    // Removed on every early return. Only a crash leaves it behind.
    let mut temporary = tempfile::Builder::new()
        .prefix(&temporary_prefix(path))
        .permissions(Permissions::from_mode(0o600))
        .tempfile_in(folder)
        .map_err(temporary_error)?;
    hook(Step::Created).map_err(temporary_error)?;
    temporary.write_all(&bytes).map_err(temporary_error)?;
    temporary.as_file().sync_all().map_err(temporary_error)?;
    hook(Step::Written).map_err(temporary_error)?;
    let (_, written) = verify(temporary.path(), &bytes).map_err(temporary_error)?;
    if let Some(existing) = &found {
        if written.uid() != existing.metadata.uid() {
            return Err(SaveFailure::OtherOwner.into());
        }
        copy_access(existing, temporary.as_file())
            .and_then(|()| temporary.as_file().sync_all())
            .map_err(temporary_error)?;
    }
    hook(Step::Verified).map_err(temporary_error)?;

    let backup = match &found {
        Some(existing) => Some(
            back_up(path, existing)
                .map_err(|error| SaveError::from(SaveFailure::Backup(error.kind())))?,
        ),
        None => None,
    };
    let fail = |failure| SaveError {
        failure,
        backup: backup.clone(),
    };
    hook(Step::BackedUp).map_err(|e| fail(SaveFailure::Io(e.kind())))?;

    let now = inspect(path, limit).map_err(|e| fail(e.failure))?;
    match (&found, &now) {
        (None, None) => {}
        (None, Some(_)) => return Err(fail(SaveFailure::Appeared)),
        (Some(_), None) => return Err(fail(SaveFailure::Missing)),
        (Some(before), Some(after)) if before.disk != after.disk => {
            return Err(fail(SaveFailure::Changed));
        }
        _ => {}
    }
    hook(Step::Rechecked).map_err(|e| fail(SaveFailure::Io(e.kind())))?;

    let renamed = match &found {
        Some(_) => temporary.persist(path),
        // Fails if anything is there.
        None => persist_new(temporary, path),
    };
    renamed.map_err(|error| {
        fail(match error.error.kind() {
            io::ErrorKind::AlreadyExists => SaveFailure::Appeared,
            kind => SaveFailure::Io(kind),
        })
    })?;

    let unconfirmed = |_| fail(SaveFailure::Unconfirmed);
    hook(Step::Renamed).map_err(unconfirmed)?;
    sync_folder(folder).map_err(unconfirmed)?;
    hook(Step::Flushed).map_err(unconfirmed)?;
    let (file, metadata) = verify(path, &bytes).map_err(unconfirmed)?;
    if backup.is_some() {
        remove_old_backups(path);
    }
    Ok(saved(disk(&file, &metadata, bytes), backup, true))
}

/// Fails if anything is at the path.
fn persist_new(temporary: NamedTempFile, path: &Path) -> Result<File, PersistError> {
    match temporary.persist_noclobber(path) {
        Err(failed) if failed.error.kind() != io::ErrorKind::AlreadyExists => {
            persist_over_empty(failed.file, path)
        }
        done => done,
    }
}

/// For file systems with neither an exclusive rename nor links. An empty file
/// takes the name first. Creating it is exclusive.
fn persist_over_empty(temporary: NamedTempFile, path: &Path) -> Result<File, PersistError> {
    if let Err(error) = OpenOptions::new().write(true).create_new(true).open(path) {
        return Err(PersistError {
            error,
            file: temporary,
        });
    }
    temporary.persist(path).inspect_err(|_| {
        // Still the empty file made above.
        let _ = fs::remove_file(path);
    })
}

/// Reopens and compares.
fn verify(path: &Path, bytes: &[u8]) -> io::Result<(File, Metadata)> {
    let (mut file, metadata) = open_regular(path)?;
    if read_limited_to(&mut file, bytes.len())? != bytes {
        return Err(io::Error::other("the content differs after writing"));
    }
    Ok((file, metadata))
}

fn read_limited_to(file: &mut File, len: usize) -> io::Result<Vec<u8>> {
    use std::io::Read;
    let mut bytes = Vec::with_capacity(len);
    file.take(len as u64 + 1).read_to_end(&mut bytes)?;
    Ok(bytes)
}

fn sync_folder(folder: &Path) -> io::Result<()> {
    match File::open(folder)?.sync_all() {
        // Some file systems cannot flush a folder.
        Err(error)
            if matches!(
                error.kind(),
                io::ErrorKind::InvalidInput | io::ErrorKind::Unsupported
            ) =>
        {
            Ok(())
        }
        result => result,
    }
}

/// Hidden and recognizable. Long names are cut to stay within limits.
fn temporary_prefix(path: &Path) -> String {
    let name = path.file_name().unwrap_or_default().to_string_lossy();
    let short: String = name.chars().take(40).collect();
    format!(".{short}{TEMPORARY_MARK}")
}

/// Group, ACL, user attributes and permission bits of the replaced file.
fn copy_access(from: &Existing, to: &File) -> io::Result<()> {
    if to.metadata()?.gid() != from.metadata.gid() {
        rustix::fs::fchown(to, None, Some(Gid::from_raw(from.metadata.gid())))?;
    }
    copy_attributes(&from.file, to)?;
    to.set_permissions(Permissions::from_mode(from.metadata.mode() & 0o777))
}

fn copy_attributes(from: &File, to: &File) -> io::Result<()> {
    use rustix::io::Errno;
    let mut names = vec![0u8; 64 * 1024];
    let length = match rustix::fs::flistxattr(from, &mut names[..]) {
        Ok(length) => length,
        Err(Errno::NOTSUP) => return Ok(()),
        // rclone answers so for every file, because it has no attributes.
        Err(Errno::IO | Errno::NOSYS) if is_fuse(from) => return Ok(()),
        Err(error) => return Err(error.into()),
    };
    let mut value = vec![0u8; 64 * 1024];
    for name in names[..length].split(|&b| b == 0) {
        // Security and trusted attributes are assigned by the system.
        if name.starts_with(b"user.") || name == b"system.posix_acl_access" {
            let length = rustix::fs::fgetxattr(from, name, &mut value[..])?;
            rustix::fs::fsetxattr(to, name, &value[..length], XattrFlags::empty())?;
        }
    }
    Ok(())
}

/// The parts of a backup name around its number.
fn backup_name(path: &Path) -> (OsString, OsString) {
    let stem = path.file_stem().unwrap_or_default();
    let mut prefix = stem.to_owned();
    prefix.push(".backup-");
    let mut suffix = OsString::new();
    if let Some(extension) = path.extension() {
        suffix.push(".");
        suffix.push(extension);
    }
    (prefix, suffix)
}

fn backups(path: &Path) -> Vec<(u32, PathBuf)> {
    let folder = path.parent().expect("a file path has a folder");
    let (prefix, suffix) = backup_name(path);
    fs::read_dir(folder)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|entry| {
            let name = entry.file_name();
            name.as_encoded_bytes()
                .strip_prefix(prefix.as_encoded_bytes())?
                .strip_suffix(suffix.as_encoded_bytes())
                .and_then(|number| std::str::from_utf8(number).ok()?.parse::<u32>().ok())
                .map(|number| (number, entry.path()))
        })
        .collect()
}

fn mark_value(file: &File) -> io::Result<String> {
    let metadata = file.metadata()?;
    Ok(format!("{}.{}", metadata.mtime(), metadata.mtime_nsec()))
}

fn mark_backup(file: &File) -> io::Result<()> {
    let value = mark_value(file)?;
    rustix::fs::fsetxattr(file, BACKUP_MARK, value.as_bytes(), XattrFlags::empty())?;
    Ok(())
}

fn is_our_backup(path: &Path) -> io::Result<bool> {
    let (file, metadata) = open_regular(path)?;
    let mut value = [0u8; 64];
    let length = rustix::fs::fgetxattr(&file, BACKUP_MARK, &mut value[..])?;
    Ok(metadata.is_file() && value[..length] == *mark_value(&file)?.as_bytes())
}

/// Runs only after a confirmed save. A failure here loses nothing.
fn remove_old_backups(path: &Path) {
    let mut ours = backups(path);
    ours.retain(|(_, backup)| is_our_backup(backup).unwrap_or(false));
    ours.sort_by_key(|(number, _)| std::cmp::Reverse(*number));
    for (_, backup) in ours.iter().skip(KEPT_BACKUPS) {
        let _ = fs::remove_file(backup);
    }
}

/// `paper.md` is copied to `paper.backup-1.md`, then `-2` and so on.
/// A backup is never overwritten.
fn back_up(path: &Path, existing: &Existing) -> io::Result<PathBuf> {
    let folder = path.parent().expect("a file path has a folder");
    let (prefix, suffix) = backup_name(path);
    let mut number = backups(path).into_iter().map(|(n, _)| n).max().unwrap_or(0);
    let (mut file, backup) = loop {
        number = number.checked_add(1).ok_or(io::ErrorKind::AlreadyExists)?;
        let mut name = prefix.clone();
        name.push(number.to_string());
        name.push(&suffix);
        let backup = folder.join(name);
        match OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&backup)
        {
            Ok(file) => break (file, backup),
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
            Err(error) => return Err(error),
        }
    };
    let bytes = &existing.disk.bytes;
    let done = file
        .write_all(bytes)
        .and_then(|()| copy_access(existing, &file))
        .and_then(|()| {
            // Without attribute support the backup is simply kept forever.
            let _ = mark_backup(&file);
            file.sync_all()
        })
        .and_then(|()| verify(&backup, bytes))
        .and_then(|_| sync_folder(folder));
    if let Err(error) = done {
        // This half-made copy is ours and useless.
        let _ = fs::remove_file(&backup);
        return Err(error);
    }
    Ok(backup)
}

#[cfg(test)]
mod tests;
