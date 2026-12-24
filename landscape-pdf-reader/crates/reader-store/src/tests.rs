use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::mpsc::{Receiver, channel};
use std::thread;
use std::time::Duration;

use reader_core::annotations::{Annotation, AnnotationId, Edit, FromStore, Ink, Kind, ToStore};
use reader_core::protocol::FileId;
use reader_core::session::Session;
use reader_core::{DocumentId, PageRect, Revision};
use rusqlite::Connection;
use sha2::{Digest, Sha256};

use crate::fingerprint::{Fingerprint, file_id_at, recognize, stamp};
use crate::worker::{Event, Worker};
use crate::{SessionFile, Store, start};

const A: DocumentId = DocumentId(1);
const B: DocumentId = DocumentId(2);

struct Folder(PathBuf);

impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU32 = AtomicU32::new(0);
        let number = NEXT.fetch_add(1, Ordering::Relaxed);
        let name = format!("reader-store-{}-{number}", std::process::id());
        let path = std::env::temp_dir().join(name);
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn database(&self) -> PathBuf {
        self.0.join("data/notes.sqlite")
    }

    fn file(&self, name: &str, content: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::write(&path, content).unwrap();
        path
    }

    fn sql(&self) -> Connection {
        Connection::open(self.database()).unwrap()
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        #[cfg(unix)]
        let _ = set_mode(&self.0.join("data"), 0o700);
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[cfg(unix)]
fn set_mode(path: &Path, mode: u32) -> std::io::Result<()> {
    use std::os::unix::fs::PermissionsExt;
    fs::set_permissions(path, fs::Permissions::from_mode(mode))
}

/// The file at a path, as the PDF worker would report it.
fn shown(path: &Path) -> FileId {
    file_id_at(path).unwrap_or_default()
}

fn load(document: DocumentId, path: &Path) -> ToStore {
    ToStore::Load {
        document,
        revision: Revision(7),
        path: path.into(),
        file: shown(path),
    }
}

fn put(document: DocumentId, annotations: &[Annotation]) -> ToStore {
    ToStore::Save {
        document,
        edits: annotations.iter().cloned().map(Edit::Put).collect(),
    }
}

fn next(receiver: &Receiver<FromStore>) -> FromStore {
    receiver.recv_timeout(Duration::from_secs(20)).unwrap()
}

impl Store {
    fn ask(&self, request: ToStore) -> FromStore {
        self.sender.send(request).unwrap();
        next(&self.receiver)
    }

    /// The annotations and the ones to review.
    fn load(&self, document: DocumentId, path: &Path) -> (Vec<Annotation>, Vec<Annotation>) {
        loaded(self.ask(load(document, path)))
    }

    /// Returns the answers that were not read.
    fn end(self) -> Vec<FromStore> {
        drop(self.sender);
        self.thread.join().unwrap();
        self.receiver.iter().collect()
    }
}

fn loaded(answer: FromStore) -> (Vec<Annotation>, Vec<Annotation>) {
    match answer {
        FromStore::Loaded {
            revision: Revision(7),
            annotations,
            review,
            ..
        } => (annotations, review),
        other => panic!("{other:?}"),
    }
}

fn unsaved(answer: FromStore) -> usize {
    match answer {
        FromStore::SaveFailed { unsaved, .. } => unsaved,
        other => panic!("{other:?}"),
    }
}

fn load_error(answer: FromStore) -> String {
    match answer {
        FromStore::LoadFailed { message, .. } => message,
        other => panic!("{other:?}"),
    }
}

fn note(id: u64, note: &str) -> Annotation {
    Annotation {
        id: AnnotationId(id),
        page: 3,
        kind: Kind::Point,
        ink: Ink::Yellow,
        rects: vec![PageRect {
            left: 1.0,
            top: 2.0,
            right: 1.0,
            bottom: 2.0,
        }],
        text: String::new(),
        note: note.into(),
        created: 5,
        modified: 6,
    }
}

#[test]
fn a_restart_keeps_everything() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let hash = Sha256::digest(fs::read(&pdf).unwrap());
    let kinds = [
        Kind::Highlight,
        Kind::Underline,
        Kind::StrikeOut,
        Kind::Point,
        Kind::Point,
    ];
    let inks = [Ink::Yellow, Ink::Green, Ink::Blue, Ink::Pink, Ink::Orange];
    let all: Vec<_> = (0u32..5)
        .map(|page| Annotation {
            // The first ID does not fit a signed number.
            id: AnnotationId(u64::MAX - u64::from(page)),
            page,
            kind: kinds[page as usize],
            ink: inks[page as usize],
            rects: vec![
                PageRect {
                    left: 0.1,
                    top: -1.0 / 3.0,
                    right: f32::MAX,
                    bottom: f32::MIN_POSITIVE,
                };
                page as usize + 1
            ],
            text: "linha 1\nção \0 end".into(),
            note: "it's a \"note\"".into(),
            created: 1_800_000_000_000,
            modified: u64::MAX,
        })
        .collect();

    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf), (vec![], vec![]));
    assert_eq!(store.ask(put(A, &all)), FromStore::Saved);
    let edits = vec![
        Edit::Put(note(1, "gone")),
        Edit::Remove(AnnotationId(1)),
        Edit::Remove(AnnotationId(99)),
    ];
    let save = ToStore::Save { document: A, edits };
    assert_eq!(store.ask(save), FromStore::Saved);
    assert!(store.end().is_empty());

    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf), (all, vec![]));
    store.end();
    assert_eq!(Sha256::digest(fs::read(&pdf).unwrap()), hash);
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = |path: &Path| fs::metadata(path).unwrap().permissions().mode() & 0o777;
        assert_eq!(mode(&folder.database()), 0o600);
        assert_eq!(mode(folder.database().parent().unwrap()), 0o700);
    }
}

#[test]
fn moved_and_copied_files_share_their_notes() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "one")]));

    let copy = folder.0.join("copy.pdf");
    fs::copy(&pdf, &copy).unwrap();
    assert_eq!(store.load(B, &copy).0, [note(1, "one")]);
    store.ask(put(B, &[note(2, "two")]));

    fs::create_dir(folder.0.join("moved")).unwrap();
    let moved = folder.0.join("moved/renamed.pdf");
    fs::rename(&pdf, &moved).unwrap();
    let both = vec![note(1, "one"), note(2, "two")];
    assert_eq!(store.load(A, &moved), (both, vec![]));
    store.end();
}

#[test]
fn notes_of_a_replaced_file_wait_for_the_decision_to_attach() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "old");
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "old")]));

    folder.file("a.pdf", "newer");
    assert_eq!(store.load(A, &pdf), (vec![], vec![note(1, "old")]));
    assert_eq!(store.ask(put(A, &[note(2, "new")])), FromStore::Saved);
    store.end();

    let store = start(folder.database());
    let undecided = (vec![note(2, "new")], vec![note(1, "old")]);
    assert_eq!(store.load(A, &pdf), undecided);
    let attach = ToStore::Review {
        document: A,
        attach: true,
    };
    let both = (vec![note(1, "old"), note(2, "new")], vec![]);
    assert_eq!(loaded(store.ask(attach)), both);
    store.end();

    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf), both);
    // The old content keeps its own copy.
    let old = folder.file("old.pdf", "old");
    assert_eq!(store.load(B, &old), (vec![note(1, "old")], vec![]));
    folder.file("a.pdf", "old");
    let back = (vec![note(1, "old")], vec![note(2, "new")]);
    assert_eq!(store.load(A, &pdf), back);
    store.end();
}

#[test]
fn notes_can_stay_with_the_old_content() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "old");
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "old")]));
    folder.file("a.pdf", "newer");
    assert_eq!(store.load(A, &pdf).1, [note(1, "old")]);
    let keep = ToStore::Review {
        document: A,
        attach: false,
    };
    assert_eq!(loaded(store.ask(keep)), (vec![], vec![]));
    assert_eq!(store.load(A, &pdf), (vec![], vec![]));
    store.end();

    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf), (vec![], vec![]));
    let old = folder.file("old.pdf", "old");
    assert_eq!(store.load(B, &old), (vec![note(1, "old")], vec![]));
    // The newer content has no notes to review.
    folder.file("a.pdf", "old");
    assert_eq!(store.load(A, &pdf), (vec![note(1, "old")], vec![]));
    store.end();
}

#[test]
fn a_file_replaced_twice_still_offers_the_first_notes() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "1");
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "one")]));
    folder.file("a.pdf", "22");
    store.load(A, &pdf);
    store.ask(put(A, &[note(2, "two")]));
    folder.file("a.pdf", "333");
    let (annotations, mut review) = store.load(A, &pdf);
    review.sort_by_key(|a| a.id);
    assert_eq!(annotations, []);
    assert_eq!(review, [note(1, "one"), note(2, "two")]);
    store.end();
}

#[test]
fn one_save_is_one_transaction() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let store = start(folder.database());
    store.load(A, &pdf);
    let sql = folder.sql();
    sql.execute_batch(
        "CREATE TRIGGER refuse BEFORE INSERT ON annotations WHEN NEW.id = 2
            BEGIN SELECT RAISE(ABORT, 'refused'); END",
    )
    .unwrap();
    let count = || -> i64 {
        sql.query_row("SELECT count(*) FROM annotations", [], |row| row.get(0))
            .unwrap()
    };
    let both = [note(1, "one"), note(2, "two")];
    assert_eq!(unsaved(store.ask(put(A, &both))), 2);
    assert_eq!(count(), 0);
    sql.execute_batch("DROP TRIGGER refuse").unwrap();
    assert_eq!(store.ask(ToStore::Retry), FromStore::Saved);
    assert_eq!(count(), 2);
    store.end();
}

#[test]
fn a_locked_database_keeps_saves_in_order() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let other = folder.file("b.pdf", "other");
    let store = start(folder.database());
    store.load(A, &pdf);
    let sql = folder.sql();
    sql.execute_batch("BEGIN IMMEDIATE").unwrap();
    assert_eq!(unsaved(store.ask(put(A, &[note(1, "first")]))), 1);
    let last = [note(1, "last"), note(2, "two")];
    assert_eq!(unsaved(store.ask(put(A, &last))), 3);

    // Closed and opened again, the unsaved edits are still shown.
    store.sender.send(ToStore::Close { document: A }).unwrap();
    assert_eq!(store.load(A, &pdf).0, last);
    // New content can be read, although it cannot be recorded.
    assert_eq!(store.load(B, &other), (vec![], vec![]));
    store.sender.send(ToStore::Close { document: A }).unwrap();

    sql.execute_batch("COMMIT").unwrap();
    assert_eq!(store.ask(ToStore::Retry), FromStore::Saved);
    store.end();
    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf).0, last);
    store.end();
}

#[test]
fn a_decision_that_cannot_be_stored_is_asked_again() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "old");
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "old")]));
    folder.file("a.pdf", "newer");
    let sql = folder.sql();
    sql.execute_batch("BEGIN IMMEDIATE").unwrap();
    let asked = (vec![], vec![note(1, "old")]);
    assert_eq!(store.load(A, &pdf), asked);
    let attach = ToStore::Review {
        document: A,
        attach: true,
    };
    assert_eq!(unsaved(store.ask(attach.clone())), 0);
    assert_eq!(loaded(next(&store.receiver)), asked);
    sql.execute_batch("COMMIT").unwrap();
    assert_eq!(loaded(store.ask(attach)), (vec![note(1, "old")], vec![]));
    store.end();
}

#[test]
fn a_lock_at_the_end_reports_the_loss() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let store = start(folder.database());
    store.load(A, &pdf);
    let sql = folder.sql();
    sql.execute_batch("BEGIN IMMEDIATE").unwrap();
    assert_eq!(unsaved(store.ask(put(A, &[note(1, "one")]))), 1);
    let answers = store.end();
    assert!(matches!(
        answers[..],
        [FromStore::SaveFailed { unsaved: 1, .. }]
    ));
}

#[cfg(unix)]
#[test]
fn a_read_only_folder_shows_notes_and_keeps_edits() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "one")]));
    store.end();

    let data = folder.database().parent().unwrap().to_path_buf();
    set_mode(&data, 0o500).unwrap();
    if File::create(data.join("probe")).is_ok() {
        return; // Permissions do not stop root.
    }
    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf).0, [note(1, "one")]);
    assert_eq!(unsaved(store.ask(put(A, &[note(2, "two")]))), 1);
    set_mode(&data, 0o700).unwrap();
    assert_eq!(store.ask(ToStore::Retry), FromStore::Saved);
    store.end();
}

#[test]
fn a_database_that_cannot_be_created_is_tried_again() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let blocker = folder.file("data", "a file, not a folder");
    let store = start(folder.database());
    load_error(store.ask(load(A, &pdf)));
    fs::remove_file(blocker).unwrap();
    assert_eq!(store.load(A, &pdf), (vec![], vec![]));
    assert_eq!(store.ask(put(A, &[note(1, "one")])), FromStore::Saved);
    store.end();
}

#[test]
fn a_newer_database_is_not_changed() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    fs::create_dir(folder.0.join("data")).unwrap();
    folder
        .sql()
        .execute_batch("CREATE TABLE future (x); PRAGMA user_version = 3")
        .unwrap();
    let before = fs::read(folder.database()).unwrap();
    let store = start(folder.database());
    assert!(load_error(store.ask(load(A, &pdf))).contains("newer"));
    assert_eq!(unsaved(store.ask(put(A, &[note(1, "one")]))), 1);
    store.end();
    assert_eq!(fs::read(folder.database()).unwrap(), before);
}

#[test]
fn an_upgrade_by_another_reader_stops_the_saves() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let store = start(folder.database());
    store.load(A, &pdf);
    folder
        .sql()
        .execute_batch("PRAGMA user_version = 3")
        .unwrap();
    assert_eq!(unsaved(store.ask(put(A, &[note(1, "one")]))), 1);
    store.end();
}

#[test]
fn a_corrupt_database_is_reported_and_left_alone() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    fs::create_dir(folder.0.join("data")).unwrap();
    let garbage = "not a database ".repeat(1000);
    fs::write(folder.database(), &garbage).unwrap();
    let store = start(folder.database());
    load_error(store.ask(load(A, &pdf)));
    assert_eq!(unsaved(store.ask(put(A, &[note(1, "one")]))), 1);
    store.end();
    assert_eq!(fs::read(folder.database()).unwrap(), garbage.as_bytes());
}

#[test]
fn bad_rows_do_not_hide_the_others() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let store = start(folder.database());
    store.load(A, &pdf);
    let all: Vec<_> = (1..=9).map(|id| note(id, "note")).collect();
    store.ask(put(A, &all));
    folder
        .sql()
        .execute_batch(
            "UPDATE annotations SET kind = 'circle' WHERE id = 1;
            UPDATE annotations SET ink = 'black' WHERE id = 2;
            UPDATE annotations SET rects = x'0000c07f0000000000000000000000ff' WHERE id = 3;
            UPDATE annotations SET rects = x'00' WHERE id = 4;
            UPDATE annotations SET rects = x'00000000' WHERE id = 5;
            UPDATE annotations SET page = -1 WHERE id = 6;
            UPDATE annotations SET note = x'ff' WHERE id = 7;
            UPDATE annotations SET created = 'yesterday' WHERE id = 8;",
        )
        .unwrap();
    assert_eq!(store.load(A, &pdf).0, [note(9, "note")]);
    store.end();
}

#[test]
fn two_stores_share_one_database() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let stores = [start(folder.database()), start(folder.database())];
    for store in &stores {
        store.sender.send(load(A, &pdf)).unwrap();
        for id in 0..20 {
            // Both stores use their own IDs.
            let id = id * 2 + u64::from(std::ptr::eq(store, &stores[1]));
            store.sender.send(put(A, &[note(id, "note")])).unwrap();
        }
    }
    for store in stores {
        for answer in store.end() {
            assert!(!matches!(
                answer,
                FromStore::SaveFailed { .. } | FromStore::LoadFailed { .. }
            ));
        }
    }
    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf).0.len(), 40);
    store.end();
}

#[test]
fn a_save_right_before_the_end_is_stored() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let store = start(folder.database());
    store.sender.send(load(A, &pdf)).unwrap();
    store.sender.send(put(A, &[note(1, "one")])).unwrap();
    store.sender.send(ToStore::Close { document: A }).unwrap();
    assert_eq!(store.end(), [FromStore::Saved]);
    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf).0, [note(1, "one")]);
    store.end();
}

#[cfg(unix)]
#[test]
fn an_unchanged_file_is_not_read_again() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let mut known = Fingerprint {
        hash: [7; 32],
        stamp: Some(stamp(&fs::metadata(&pdf).unwrap())),
    };
    let hash = |known| {
        let file = recognize(&pdf, shown(&pdf), Some(known), &AtomicBool::new(false));
        file.unwrap().hash
    };
    assert_eq!(hash(known), [7; 32]);
    // Programs can set `mtime` back, but not `ctime`.
    known.stamp.as_mut().unwrap().changed -= 1;
    assert_ne!(hash(known), [7; 32]);
}

#[test]
fn a_recent_file_is_read_again() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let time = fs::metadata(&pdf).unwrap().modified().unwrap();
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "one")]));
    fs::write(&pdf, "CONTENT").unwrap();
    let file = File::options().write(true).open(&pdf).unwrap();
    file.set_modified(time).unwrap();
    assert_eq!(store.load(A, &pdf), (vec![], vec![note(1, "one")]));
    store.end();
}

#[test]
fn a_file_that_cannot_be_read_is_reported() {
    let folder = Folder::new();
    let store = start(folder.database());
    load_error(store.ask(load(A, &folder.0)));
    let pdf = folder.0.join("missing.pdf");
    load_error(store.ask(load(A, &pdf)));
    assert_eq!(unsaved(store.ask(put(A, &[note(1, "one")]))), 1);
    // The edit is stored once the file can be read.
    folder.file("missing.pdf", "content");
    assert_eq!(store.ask(load(A, &pdf)), FromStore::Saved);
    assert_eq!(loaded(next(&store.receiver)).0, [note(1, "one")]);
    assert_eq!(unsaved(store.ask(put(B, &[note(2, "two")]))), 0);
    store.end();
}

#[test]
fn a_file_that_changes_while_it_is_read_is_not_recognized() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", &"x".repeat(8 << 20));
    let stop = AtomicBool::new(false);
    thread::scope(|scope| {
        let (started, wait) = channel();
        let (pdf, stop) = (&pdf, &stop);
        scope.spawn(move || {
            let mut file = File::options().append(true).open(pdf).unwrap();
            while !stop.load(Ordering::Relaxed) {
                file.write_all(b"y").unwrap();
                let _ = started.send(());
            }
        });
        wait.recv().unwrap();
        let result = recognize(pdf, shown(pdf), None, &AtomicBool::new(false));
        stop.store(true, Ordering::Relaxed);
        assert!(result.is_err());
    });
    assert!(recognize(&pdf, shown(&pdf), None, &AtomicBool::new(false)).is_ok());
}

/// Calls the worker without its thread, so that the test chooses when the
/// result of reading a file arrives.
struct Steps {
    worker: Worker,
    events: Receiver<Event>,
    answers: Receiver<FromStore>,
}

impl Steps {
    fn new(folder: &Folder) -> Self {
        let (sender, events) = channel();
        let (answer, answers) = channel();
        Self {
            worker: Worker::new(folder.database(), sender, answer),
            events,
            answers,
        }
    }

    fn send(&mut self, request: ToStore) {
        self.worker.handle(Event::Request(request));
    }

    fn read_file(&mut self) {
        let event = self.events.recv_timeout(Duration::from_secs(20)).unwrap();
        self.worker.handle(event);
    }

    fn answers(&self) -> Vec<FromStore> {
        self.answers.try_iter().collect()
    }
}

#[test]
fn saves_do_not_wait_for_the_file_of_another_document() {
    let folder = Folder::new();
    let small = folder.file("small.pdf", "small");
    let large = folder.file("large.pdf", "large");
    let mut steps = Steps::new(&folder);
    steps.send(load(A, &small));
    steps.read_file();
    assert_eq!(steps.answers().len(), 1);

    steps.send(load(B, &large));
    steps.send(put(A, &[note(1, "one")]));
    assert_eq!(steps.answers(), [FromStore::Saved]);
    // This one waits, and so does the answer that everything is saved.
    steps.send(put(B, &[note(2, "two")]));
    steps.send(put(A, &[note(3, "three")]));
    assert_eq!(steps.answers(), []);
    let count = "SELECT count(*) FROM annotations";
    let stored: i64 = folder.sql().query_row(count, [], |r| r.get(0)).unwrap();
    assert_eq!(stored, 2);
    steps.read_file();
    let answers = steps.answers();
    assert_eq!(answers[0], FromStore::Saved);
    assert_eq!(loaded(answers[1].clone()).0, [note(2, "two")]);
}

#[test]
fn a_closed_load_is_not_answered_and_the_end_waits_for_its_edits() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let mut steps = Steps::new(&folder);
    steps.send(load(A, &pdf));
    steps.send(ToStore::Close { document: A });
    steps.read_file();
    assert_eq!(steps.answers(), []);

    steps.send(load(A, &pdf));
    steps.send(put(A, &[note(1, "one")]));
    // Loaded again: the edit belongs to the first load.
    steps.send(load(A, &pdf));
    steps.send(ToStore::Close { document: A });
    steps.worker.handle(Event::End);
    assert!(!steps.worker.is_done());
    steps.read_file();
    steps.read_file();
    assert!(steps.worker.is_done());
    assert_eq!(steps.answers(), [FromStore::Saved]);
}

#[test]
fn a_full_disk_keeps_the_edits() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let mut steps = Steps::new(&folder);
    steps.send(load(A, &pdf));
    steps.read_file();
    steps.answers();
    steps.worker.limit_pages(12);
    let long = "x".repeat(100_000);
    steps.send(put(A, &[note(1, "one"), note(2, &long)]));
    assert_eq!(unsaved(steps.answers().remove(0)), 2);
    // The worker opens the database again, which ends the limit.
    steps.send(ToStore::Retry);
    assert_eq!(steps.answers(), [FromStore::Saved]);
    steps.send(load(A, &pdf));
    steps.read_file();
    let (annotations, _) = loaded(steps.answers().remove(0));
    assert_eq!(annotations, [note(1, "one"), note(2, &long)]);
}

#[test]
fn a_file_seen_before_can_replace_one_with_notes() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "old");
    let newer = folder.file("download.pdf", "newer");
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "mine")]));
    store.load(B, &newer);
    fs::rename(&newer, &pdf).unwrap();
    assert_eq!(store.load(A, &pdf), (vec![], vec![note(1, "mine")]));
    store.end();
}

/// PDFium has the old file open when the store starts to read.
#[test]
fn a_file_replaced_after_it_was_opened_is_refused() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "old");
    let opened = load(A, &pdf);
    fs::write(folder.0.join("new"), "new").unwrap();
    fs::rename(folder.0.join("new"), &pdf).unwrap();
    let store = start(folder.database());
    for _ in 0..2 {
        assert!(load_error(store.ask(opened.clone())).contains("changed after it was opened"));
    }
    assert_eq!(unsaved(store.ask(put(A, &[note(1, "on old")]))), 1);
    assert_eq!(store.load(B, &pdf), (vec![], vec![]));
    store.end();
}

#[test]
fn two_readers_keep_the_changes_of_each_other() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let first = start(folder.database());
    first.load(A, &pdf);
    first.ask(put(A, &[note(1, "start"), note(2, "")]));
    let second = start(folder.database());
    second.load(A, &pdf);
    let stored = || {
        let third = start(folder.database());
        let all = third.load(A, &pdf).0;
        third.end();
        all
    };

    // One writes, and the other only changes the color.
    first.ask(put(A, &[note(1, "a long note")]));
    let mut green = note(1, "start");
    green.ink = Ink::Green;
    green.modified = 7;
    second.ask(put(A, &[green.clone()]));
    assert_eq!(
        (stored()[0].note.as_str(), stored()[0].ink),
        ("a long note", Ink::Green)
    );

    // Both write. Autosave repeats the text, which must not pile up.
    for text in ["mine", "mine is", "mine is longer"] {
        green.note = text.into();
        second.ask(put(A, &[green.clone()]));
    }
    assert_eq!(stored()[0].note, "a long note\n\nmine is longer");

    // A note that one reader never saw is not deleted by it.
    first.ask(put(A, &[note(2, "unseen")]));
    let edits = vec![Edit::Remove(AnnotationId(2))];
    second.ask(ToStore::Save { document: A, edits });
    assert_eq!(stored()[1].note, "unseen");
    let edits = vec![Edit::Remove(AnnotationId(2))];
    first.ask(ToStore::Save { document: A, edits });
    assert_eq!(stored().len(), 1);
    first.end();
    second.end();
}

#[test]
fn a_database_of_version_1_is_upgraded() {
    let folder = Folder::new();
    let pdf = folder.file("a.pdf", "content");
    let store = start(folder.database());
    store.load(A, &pdf);
    store.ask(put(A, &[note(1, "one")]));
    store.end();
    folder
        .sql()
        .execute_batch("ALTER TABLE files DROP COLUMN changed; PRAGMA user_version = 1")
        .unwrap();
    let store = start(folder.database());
    assert_eq!(store.load(A, &pdf).0, [note(1, "one")]);
    store.end();
}

#[test]
fn one_reader_owns_the_session() {
    let folder = Folder::new();
    let path = folder.0.join("data/session.json");
    let first = SessionFile::claim(path.clone()).unwrap().unwrap();
    assert_eq!(first.load(), Session::default());
    let session = Session {
        panel: Some([500.0, 700.0]),
        ..Session::default()
    };
    first.save(|| session.clone()).unwrap();
    assert!(SessionFile::claim(path.clone()).unwrap().is_none());
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = fs::metadata(&path).unwrap().permissions().mode();
        assert_eq!(mode & 0o777, 0o600);
    }

    // The same session is not written again.
    fs::remove_file(&path).unwrap();
    first.save(|| session.clone()).unwrap();
    assert!(!path.exists());
    first.save(Session::default).unwrap();
    first.save(|| session.clone()).unwrap();
    drop(first);

    let second = SessionFile::claim(path.clone()).unwrap().unwrap();
    assert_eq!(second.load(), session);
    fs::write(&path, "{ damaged").unwrap();
    assert_eq!(second.load(), Session::default());
}
