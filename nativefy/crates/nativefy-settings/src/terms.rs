use std::fs::OpenOptions;
use std::io;
use std::path::Path;

use rusqlite::{Connection, ErrorCode, OpenFlags, TransactionBehavior};

use crate::{Error, Store, create_private_dir};

const FILE_NAME: &str = "user.db";

/// One entry per schema version. Never edit a released entry. Append instead.
/// Terms compare byte for byte, so "pH", "PH" and "ph" stay distinct.
const MIGRATIONS: &[&str] = &["CREATE TABLE terms (term TEXT PRIMARY KEY NOT NULL) WITHOUT ROWID;"];

/// The personal dictionary.
pub struct TermStore {
    connection: Option<Connection>,
    problem: Option<Error>,
}

impl TermStore {
    /// Whether a database was ever created. Asking creates nothing.
    pub fn exists(data_dir: &Path) -> bool {
        data_dir.join(FILE_NAME).symlink_metadata().is_ok()
    }

    /// Never fails. Creates the database if it is missing.
    pub fn open(data_dir: &Path) -> Self {
        Self::open_with(data_dir, MIGRATIONS)
    }

    fn open_with(data_dir: &Path, migrations: &[&str]) -> Self {
        let mut connection = match connect(data_dir) {
            Ok(connection) => connection,
            Err(problem) => {
                return Self {
                    connection: None,
                    problem: Some(problem),
                };
            }
        };
        let problem = prepare(&mut connection, migrations).err();
        Self {
            connection: Some(connection),
            problem,
        }
    }

    /// Why changes are disabled, if they are.
    pub fn problem(&self) -> Option<Error> {
        self.problem
    }

    /// Sorted by code point. With a problem this is a best effort read.
    pub fn list(&self) -> Result<Vec<String>, Error> {
        let Some(connection) = &self.connection else {
            return Err(self.problem.unwrap_or(Error::Database));
        };
        let read = || {
            connection
                .prepare("SELECT term FROM terms ORDER BY term")?
                .query_map([], |row| row.get(0))?
                .collect::<Result<Vec<String>, _>>()
        };
        read().map_err(|error: rusqlite::Error| self.problem.unwrap_or_else(|| classify(&error)))
    }

    /// Returns false if the exact term was already there.
    pub fn add(&mut self, term: &str) -> Result<bool, Error> {
        let term = term.trim();
        if term.is_empty() || term.chars().any(char::is_control) {
            return Err(Error::InvalidTerm);
        }
        self.change("INSERT OR IGNORE INTO terms (term) VALUES (?1)", term)
    }

    /// Returns false if the exact term was not there.
    pub fn remove(&mut self, term: &str) -> Result<bool, Error> {
        self.change("DELETE FROM terms WHERE term = ?1", term.trim())
    }

    fn change(&mut self, sql: &str, term: &str) -> Result<bool, Error> {
        match (&self.connection, self.problem) {
            (Some(connection), None) => connection
                .execute(sql, [term])
                .map(|rows| rows > 0)
                .map_err(|error| classify(&error)),
            (_, problem) => Err(problem.unwrap_or(Error::Database)),
        }
    }
}

fn connect(data_dir: &Path) -> Result<Connection, Error> {
    let path = data_dir.join(FILE_NAME);
    let io_error = |error: io::Error| Error::Io(Store::Terms, error.kind());
    create_private_dir(data_dir).map_err(io_error)?;
    // Create the file first so that SQLite does not pick the permissions.
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
    match options.open(&path) {
        Err(error) if error.kind() != io::ErrorKind::AlreadyExists => return Err(io_error(error)),
        _ => {}
    }
    let flags = OpenFlags::SQLITE_OPEN_READ_WRITE | OpenFlags::SQLITE_OPEN_NO_MUTEX;
    Connection::open_with_flags(&path, flags).map_err(|error| classify(&error))
}

/// Checks the database and applies pending migrations in one transaction.
fn prepare(connection: &mut Connection, migrations: &[&str]) -> Result<(), Error> {
    let corrupt = Error::Corrupt(Store::Terms);
    let version = |connection: &Connection| {
        connection
            .query_row("PRAGMA user_version", [], |row| row.get::<_, i64>(0))
            .map_err(|error| classify(&error))
    };
    let found = version(connection)?;
    let check: String = connection
        .query_row("PRAGMA quick_check", [], |row| row.get(0))
        .map_err(|error| classify(&error))?;
    if check != "ok" {
        return Err(corrupt);
    }
    let latest = migrations.len() as i64;
    if found > latest {
        return Err(Error::NewerSchema(Store::Terms));
    }
    // Overwrite removed terms on disk.
    connection
        .pragma_update(None, "secure_delete", true)
        .map_err(|error| classify(&error))?;
    if found < latest {
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(|_| Error::MigrationFailed)?;
        // Another process may have migrated while this one waited.
        let found = version(&transaction)?;
        if found == 0 {
            let objects: i64 = transaction
                .query_row("SELECT count(*) FROM sqlite_schema", [], |row| row.get(0))
                .map_err(|error| classify(&error))?;
            if objects > 0 {
                return Err(corrupt);
            }
        }
        let pending = usize::try_from(found).map_err(|_| corrupt)?;
        for migration in migrations.iter().skip(pending) {
            transaction
                .execute_batch(migration)
                .map_err(|_| Error::MigrationFailed)?;
        }
        transaction
            .pragma_update(None, "user_version", latest)
            .and_then(|()| transaction.commit())
            .map_err(|_| Error::MigrationFailed)?;
    } else {
        connection
            .prepare("SELECT term FROM terms")
            .map_err(|_| corrupt)?;
    }
    Ok(())
}

/// Drops SQLite messages, which may quote paths or terms.
fn classify(error: &rusqlite::Error) -> Error {
    match error.sqlite_error_code() {
        Some(ErrorCode::NotADatabase | ErrorCode::DatabaseCorrupt) => Error::Corrupt(Store::Terms),
        Some(ErrorCode::ReadOnly | ErrorCode::PermissionDenied | ErrorCode::CannotOpen) => {
            Error::Io(Store::Terms, io::ErrorKind::PermissionDenied)
        }
        Some(ErrorCode::DiskFull) => Error::Io(Store::Terms, io::ErrorKind::StorageFull),
        _ => Error::Database,
    }
}

#[cfg(test)]
mod tests {
    use std::fs;

    use super::*;

    #[test]
    fn failed_migration_rolls_back_and_keeps_data() {
        let dir = tempfile::tempdir().unwrap();
        TermStore::open(dir.path()).add("kinase").unwrap();
        let before = fs::read(dir.path().join(FILE_NAME)).unwrap();

        let broken = [
            MIGRATIONS[0],
            "DELETE FROM terms; CREATE TABLE extra (x);",
            "THIS IS NOT SQL",
        ];
        let mut store = TermStore::open_with(dir.path(), &broken);
        assert_eq!(store.problem(), Some(Error::MigrationFailed));
        assert_eq!(store.list().unwrap(), ["kinase"]);
        assert_eq!(store.add("new"), Err(Error::MigrationFailed));
        assert_eq!(store.remove("kinase"), Err(Error::MigrationFailed));
        drop(store);

        assert_eq!(fs::read(dir.path().join(FILE_NAME)).unwrap(), before);
        assert_eq!(TermStore::open(dir.path()).problem(), None);
    }

    #[test]
    fn successful_migration_keeps_data() {
        let dir = tempfile::tempdir().unwrap();
        TermStore::open(dir.path()).add("kinase").unwrap();
        let next = [MIGRATIONS[0], "ALTER TABLE terms ADD COLUMN note TEXT;"];
        let store = TermStore::open_with(dir.path(), &next);
        assert_eq!(store.problem(), None);
        assert_eq!(store.list().unwrap(), ["kinase"]);
        drop(store);
        // The older build now sees a newer schema.
        let old = TermStore::open(dir.path());
        assert_eq!(old.problem(), Some(Error::NewerSchema(Store::Terms)));
        assert_eq!(old.list().unwrap(), ["kinase"]);
    }
}
