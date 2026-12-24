//! The SQLite file. Every change is one transaction.

use std::borrow::Cow;
use std::error::Error;
use std::fs::{DirBuilder, OpenOptions};
use std::io::ErrorKind;
#[cfg(unix)]
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::path::Path;
use std::time::Duration;

use reader_core::PageRect;
use reader_core::annotations::{Annotation, AnnotationId, Edit, Ink, Kind};
use rusqlite::{
    Connection, OpenFlags, OptionalExtension, Row, Transaction, TransactionBehavior, params,
};

use crate::fingerprint::{Fingerprint, Hash, Stamp};

pub type Result<T> = std::result::Result<T, Box<dyn Error>>;

const VERSION: i64 = 2;
/// Another reader can hold the database for a moment.
const BUSY_TIMEOUT: Duration = Duration::from_secs(2);

/// `contents` lists what was seen. `files` is the last content of each path.
/// `reviews` holds the notes of old content that a replaced file may take over.
const SCHEMA: &str = "
CREATE TABLE contents (hash BLOB PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE files (
    path BLOB PRIMARY KEY,
    content BLOB NOT NULL,
    size INTEGER,
    mtime INTEGER,
    changed INTEGER
) WITHOUT ROWID;
CREATE TABLE annotations (
    content BLOB NOT NULL,
    id INTEGER NOT NULL,
    page INTEGER NOT NULL,
    kind TEXT NOT NULL,
    ink TEXT NOT NULL,
    rects BLOB NOT NULL,
    text TEXT NOT NULL,
    note TEXT NOT NULL,
    created INTEGER NOT NULL,
    modified INTEGER NOT NULL,
    PRIMARY KEY (content, id)
);
CREATE TABLE reviews (
    old BLOB NOT NULL,
    new BLOB NOT NULL,
    decided INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (old, new)
) WITHOUT ROWID;
PRAGMA user_version = 2;
";

const UPGRADE_1: &str = "
ALTER TABLE files ADD COLUMN changed INTEGER;
PRAGMA user_version = 2;
";

pub fn open(path: &Path) -> Result<Connection> {
    if let Some(folder) = path.parent() {
        let mut builder = DirBuilder::new();
        #[cfg(unix)]
        builder.mode(0o700);
        builder.recursive(true).create(folder)?;
    }
    // SQLite would create the file readable by everyone. On Windows the folder of
    // the user is private already.
    let mut options = OpenOptions::new();
    #[cfg(unix)]
    options.mode(0o600);
    if let Err(error) = options.write(true).create_new(true).open(path)
        && error.kind() != ErrorKind::AlreadyExists
    {
        return Err(error.into());
    }
    let flags = OpenFlags::SQLITE_OPEN_READ_WRITE | OpenFlags::SQLITE_OPEN_NO_MUTEX;
    let mut connection = Connection::open_with_flags(path, flags)?;
    connection.busy_timeout(BUSY_TIMEOUT)?;
    if version(&connection)? == 0 {
        let change = connection.transaction_with_behavior(TransactionBehavior::Immediate)?;
        // Another reader may have created the tables since.
        if version(&change)? == 0 {
            let tables: i64 =
                change.query_row("SELECT count(*) FROM sqlite_schema", [], |row| row.get(0))?;
            if tables > 0 {
                return Err("the file is not a notes database".into());
            }
            change.execute_batch(SCHEMA)?;
            change.commit()?;
        }
    }
    if version(&connection)? == 1 {
        let change = connection.transaction_with_behavior(TransactionBehavior::Immediate)?;
        if version(&change)? == 1 {
            change.execute_batch(UPGRADE_1)?;
            change.commit()?;
        }
    }
    check_version(&connection)?;
    // Also keeps a finished transaction through a power failure.
    connection.pragma_update(None, "synchronous", "EXTRA")?;
    #[cfg(unix)]
    keep_private(path)?;
    Ok(connection)
}

#[cfg(unix)]
fn keep_private(path: &Path) -> Result<()> {
    use std::fs::{self, Permissions};
    use std::os::unix::fs::PermissionsExt;
    if fs::metadata(path)?.permissions().mode() & 0o077 != 0 {
        // A read-only database still shows its notes.
        let _ = fs::set_permissions(path, Permissions::from_mode(0o600));
    }
    Ok(())
}

#[cfg(unix)]
fn path_key(path: &Path) -> Cow<'_, [u8]> {
    use std::os::unix::ffi::OsStrExt;
    path.as_os_str().as_bytes().into()
}

#[cfg(windows)]
fn path_key(path: &Path) -> Cow<'_, [u8]> {
    path.to_string_lossy().into_owned().into_bytes().into()
}

fn version(connection: &Connection) -> rusqlite::Result<i64> {
    connection.pragma_query_value(None, "user_version", |row| row.get(0))
}

fn check_version(connection: &Connection) -> Result<()> {
    match version(connection)? {
        VERSION => Ok(()),
        newer if newer > VERSION => {
            Err("the notes database was made by a newer version of the reader".into())
        }
        _ => Err("the notes database has an unknown version".into()),
    }
}

fn change(connection: &mut Connection) -> Result<Transaction<'_>> {
    let change = connection.transaction_with_behavior(TransactionBehavior::Immediate)?;
    // A newer reader may have upgraded the file while it was open here.
    check_version(&change)?;
    Ok(change)
}

/// What was recorded for a path.
pub fn known(connection: &Connection, path: &Path) -> Result<Option<Fingerprint>> {
    let query = "SELECT content, size, mtime, changed FROM files WHERE path = ?1";
    let known = connection.query_row(query, [path_key(path)], |row| {
        let stamp = match (row.get(1)?, row.get(2)?, row.get(3)?) {
            (Some(size), Some(mtime), Some(changed)) => Some(Stamp {
                size,
                mtime,
                changed,
            }),
            _ => None,
        };
        Ok(Fingerprint {
            hash: row.get(0)?,
            stamp,
        })
    });
    Ok(known.optional()?)
}

/// Old contents whose notes wait for a decision about `new` at `path`.
/// `pending` tells whether edits for a content still wait to be stored.
pub fn reviews(
    connection: &Connection,
    path: &Path,
    new: &Hash,
    pending: impl Fn(&Hash) -> bool,
) -> Result<Vec<Hash>> {
    let undecided = |new: &Hash| -> rusqlite::Result<Vec<Hash>> {
        connection
            .prepare("SELECT old FROM reviews WHERE new = ?1 AND decided = 0")?
            .query_map([new], |row| row.get(0))?
            .collect()
    };
    // Whether `new` lacks notes of the old content and nobody decided about it.
    let asks = |old: &Hash| -> rusqlite::Result<bool> {
        let query = "SELECT NOT EXISTS
                (SELECT 1 FROM reviews WHERE old = ?1 AND new = ?2 AND decided = 1)
            AND (?3 OR EXISTS (SELECT 1 FROM annotations WHERE content = ?1
                AND id NOT IN (SELECT id FROM annotations WHERE content = ?2)))";
        connection.query_row(query, params![old, new, pending(old)], |row| row.get(0))
    };
    let mut candidates = undecided(new)?;
    if let Some(previous) = known(connection, path)?
        && previous.hash != *new
    {
        // Replaced twice before a decision: the first notes are still offered.
        candidates.extend(undecided(&previous.hash)?);
        candidates.push(previous.hash);
    }
    candidates.sort();
    candidates.dedup();
    let mut old = Vec::new();
    for candidate in candidates {
        if candidate != *new && asks(&candidate)? {
            old.push(candidate);
        }
    }
    Ok(old)
}

/// Records the content of a file. Returns the same as `reviews`.
pub fn record(
    connection: &mut Connection,
    path: &Path,
    file: &Fingerprint,
    pending: impl Fn(&Hash) -> bool,
) -> Result<Vec<Hash>> {
    let change = change(connection)?;
    let reviews = reviews(&change, path, &file.hash, pending)?;
    for old in &reviews {
        change.execute(
            "INSERT OR IGNORE INTO reviews (old, new) VALUES (?1, ?2)",
            [old, &file.hash],
        )?;
    }
    change.execute("INSERT OR IGNORE INTO contents VALUES (?1)", [file.hash])?;
    change.execute(
        "INSERT OR REPLACE INTO files (path, content, size, mtime, changed)
            VALUES (?1, ?2, ?3, ?4, ?5)",
        params![
            path_key(path),
            file.hash,
            file.stamp.map(|stamp| stamp.size),
            file.stamp.map(|stamp| stamp.mtime),
            file.stamp.map(|stamp| stamp.changed),
        ],
    )?;
    change.commit()?;
    Ok(reviews)
}

/// Stores the decision about the notes of `old` contents. A pair that another
/// reader decided meanwhile is left alone.
pub fn decide(connection: &mut Connection, old: &[Hash], new: &Hash, attach: bool) -> Result<()> {
    let change = change(connection)?;
    for old in old {
        let decided = change.execute(
            "UPDATE reviews SET decided = 1 WHERE old = ?1 AND new = ?2 AND decided = 0",
            [old, new],
        )?;
        if decided == 1 && attach {
            change.execute(
                "INSERT OR IGNORE INTO annotations
                    (content, id, page, kind, ink, rects, text, note, created, modified)
                    SELECT ?2, id, page, kind, ink, rects, text, note, created, modified
                    FROM annotations WHERE content = ?1",
                [old, new],
            )?;
        }
    }
    change.commit()?;
    Ok(())
}

/// An edit, and the annotation as the reader saw it before.
pub type Change = (Edit, Option<Annotation>);

/// Adds what another reader did to the same annotation since it was loaded here.
/// `None` means that the edit must not happen.
pub fn merge((edit, seen): &Change, stored: Option<&Annotation>) -> Option<Edit> {
    let Some(stored) = stored.filter(|stored| seen.as_ref() != Some(stored)) else {
        return Some(edit.clone());
    };
    let seen_note = seen.as_ref().map_or("", |seen| &seen.note);
    let Edit::Put(new) = edit else {
        // The reader deletes a note without knowing its new text.
        let known = stored.note.is_empty() || stored.note == seen_note;
        return known.then(|| edit.clone());
    };
    let mut new = new.clone();
    if seen.as_ref().is_some_and(|seen| seen.ink == new.ink) {
        new.ink = stored.ink;
    }
    let nothing_new = seen.is_none() && stored.note.contains(&new.note);
    if new.note == seen_note || nothing_new {
        new.note.clone_from(&stored.note);
    } else if stored.note != seen_note && stored.note != new.note {
        // Both texts stay. The end can be an earlier state of this one.
        let other = stored.note.strip_suffix(seen_note).unwrap_or(&stored.note);
        new.note = format!("{}\n\n{}", other.trim_end(), new.note)
            .trim()
            .to_owned();
    }
    Some(Edit::Put(new))
}

pub fn save(connection: &mut Connection, content: &Hash, changes: &[Change]) -> Result<()> {
    let change = change(connection)?;
    for edit in changes {
        let stored = change
            .prepare_cached(&format!("{SELECT} WHERE content = ?1 AND id = ?2"))?
            .query_row(params![content, edit.0.id().0 as i64], |row| {
                Ok(annotation(row))
            })
            .optional()?;
        match merge(edit, stored.flatten().as_ref()) {
            None => {}
            Some(Edit::Put(annotation)) => put(&change, content, &annotation)?,
            Some(Edit::Remove(id)) => {
                change.execute(
                    "DELETE FROM annotations WHERE content = ?1 AND id = ?2",
                    params![content, id.0 as i64],
                )?;
            }
        }
    }
    change.commit()?;
    Ok(())
}

// SQLite integers are signed, so 64-bit values keep their bits, not their sign.
fn put(connection: &Connection, content: &Hash, annotation: &Annotation) -> rusqlite::Result<()> {
    let rects: Vec<u8> = annotation
        .rects
        .iter()
        .flat_map(|rect| [rect.left, rect.top, rect.right, rect.bottom])
        .flat_map(f32::to_le_bytes)
        .collect();
    connection.execute(
        "INSERT OR REPLACE INTO annotations
            (content, id, page, kind, ink, rects, text, note, created, modified)
            VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10)",
        params![
            content,
            annotation.id.0 as i64,
            annotation.page,
            kind_name(annotation.kind),
            ink_name(annotation.ink),
            rects,
            annotation.text,
            annotation.note,
            annotation.created as i64,
            annotation.modified as i64,
        ],
    )?;
    Ok(())
}

const SELECT: &str =
    "SELECT id, page, kind, ink, rects, text, note, created, modified FROM annotations";

/// Skips rows that cannot be understood. They stay in the database.
pub fn annotations(connection: &Connection, content: &Hash) -> Result<Vec<Annotation>> {
    let annotations = connection
        .prepare(&format!("{SELECT} WHERE content = ?1"))?
        .query_map([content], |row| Ok(annotation(row)))?
        .filter_map(|row| row.transpose())
        .collect::<rusqlite::Result<_>>()?;
    Ok(annotations)
}

fn annotation(row: &Row) -> Option<Annotation> {
    let bytes: Vec<u8> = row.get(4).ok()?;
    let (values, []) = bytes.as_chunks::<4>() else {
        return None;
    };
    let values: Vec<f32> = values
        .iter()
        .map(|value| f32::from_le_bytes(*value))
        .collect();
    let (rects, []) = values.as_chunks::<4>() else {
        return None;
    };
    if values.iter().any(|value| !value.is_finite()) {
        return None;
    }
    let number = |column| row.get::<_, i64>(column).ok().map(|number| number as u64);
    Some(Annotation {
        id: AnnotationId(number(0)?),
        page: row.get(1).ok()?,
        kind: kind(&row.get::<_, String>(2).ok()?)?,
        ink: ink(&row.get::<_, String>(3).ok()?)?,
        rects: rects
            .iter()
            .map(|&[left, top, right, bottom]| PageRect {
                left,
                top,
                right,
                bottom,
            })
            .collect(),
        text: row.get(5).ok()?,
        note: row.get(6).ok()?,
        created: number(7)?,
        modified: number(8)?,
    })
}

fn kind_name(kind: Kind) -> &'static str {
    match kind {
        Kind::Highlight => "highlight",
        Kind::Underline => "underline",
        Kind::StrikeOut => "strikeout",
        Kind::Point => "point",
    }
}

fn kind(name: &str) -> Option<Kind> {
    let kinds = [
        Kind::Highlight,
        Kind::Underline,
        Kind::StrikeOut,
        Kind::Point,
    ];
    kinds.into_iter().find(|kind| kind_name(*kind) == name)
}

fn ink_name(ink: Ink) -> &'static str {
    match ink {
        Ink::Yellow => "yellow",
        Ink::Green => "green",
        Ink::Blue => "blue",
        Ink::Pink => "pink",
        Ink::Orange => "orange",
    }
}

fn ink(name: &str) -> Option<Ink> {
    let inks = [Ink::Yellow, Ink::Green, Ink::Blue, Ink::Pink, Ink::Orange];
    inks.into_iter().find(|ink| ink_name(*ink) == name)
}
