//! Answers the requests. Only this thread uses the database connection. Files
//! are read on threads of their own, so a large one delays nobody else.

use std::collections::{BTreeMap, HashMap, HashSet, VecDeque};
use std::path::{self, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::Sender;
use std::thread;

use reader_core::annotations::{Annotation, AnnotationId, Annotations, Edit, FromStore, ToStore};
use reader_core::protocol::FileId;
use reader_core::{DocumentId, Revision};
use rusqlite::Connection;

use crate::database::{self, Change, Result};
use crate::fingerprint::{self, Fingerprint, Hash};

pub enum Event {
    Request(ToStore),
    /// The file of a load was read. The number names the load.
    Recognized(u64, std::result::Result<Fingerprint, String>),
    /// The sender of requests was dropped.
    End,
}

/// One load of a document.
struct Load {
    number: u64,
    document: DocumentId,
    revision: Revision,
    path: PathBuf,
    cancel: Arc<AtomicBool>,
    /// The file is still being read.
    running: bool,
    file: Option<Fingerprint>,
    /// Whether the database knows that this content is at this path.
    recorded: bool,
    /// Saves that came before the content was recognized.
    waiting: Vec<Vec<Change>>,
    /// The annotations as the reader sees them.
    seen: HashMap<AnnotationId, Annotation>,
    /// Old contents that were sent as `review`.
    review: Vec<Hash>,
}

pub struct Worker {
    database: PathBuf,
    /// Opened when needed, and again after an error.
    connection: Option<Connection>,
    events: Sender<Event>,
    answers: Sender<FromStore>,
    /// The latest load of each open document.
    loads: HashMap<DocumentId, Load>,
    /// Replaced or closed while edits waited for them.
    detached: Vec<Load>,
    /// Saves that are not in the database yet, oldest first.
    queue: VecDeque<(Hash, Vec<Change>)>,
    next_number: u64,
    /// Threads that read a file.
    reading: usize,
    ended: bool,
}

impl Worker {
    pub fn new(database: PathBuf, events: Sender<Event>, answers: Sender<FromStore>) -> Self {
        Self {
            database,
            connection: None,
            events,
            answers,
            loads: HashMap::new(),
            detached: Vec::new(),
            queue: VecDeque::new(),
            next_number: 0,
            reading: 0,
            ended: false,
        }
    }

    pub fn is_done(&self) -> bool {
        self.ended && self.reading == 0
    }

    pub fn handle(&mut self, event: Event) {
        match event {
            Event::Request(ToStore::Load {
                document,
                revision,
                path,
                file,
            }) => self.load(document, revision, path, file),
            Event::Request(ToStore::Save { document, edits }) => self.save(document, edits),
            Event::Request(ToStore::Retry) => self.store(),
            Event::Request(ToStore::Review { document, attach }) => self.review(document, attach),
            Event::Request(ToStore::Close { document }) => {
                self.detach(document);
            }
            Event::Recognized(number, file) => self.recognized(number, file),
            Event::End => {
                self.ended = true;
                if !self.queue.is_empty() {
                    self.store();
                }
            }
        }
    }

    /// Simulates a full disk until the database is opened again.
    #[cfg(test)]
    pub fn limit_pages(&self, pages: i64) {
        let connection = self.connection.as_ref().unwrap();
        let limit = connection.pragma_update_and_check(None, "max_page_count", pages, |_| Ok(()));
        limit.unwrap();
    }

    fn answer(&self, answer: FromStore) {
        let _ = self.answers.send(answer);
    }

    fn with_database<T>(&mut self, work: impl FnOnce(&mut Connection) -> Result<T>) -> Result<T> {
        let connection = match &mut self.connection {
            Some(connection) => connection,
            none => none.insert(database::open(&self.database)?),
        };
        let result = work(connection);
        if result.is_err() {
            self.connection = None;
        }
        result
    }

    fn load(&mut self, document: DocumentId, revision: Revision, path: PathBuf, shown: FileId) {
        let seen = self.loads.get_mut(&document);
        let seen = seen.map(|load| std::mem::take(&mut load.seen));
        let waiting = self.detach(document);
        let path = path::absolute(&path).unwrap_or(path);
        // Without a database the content is still recognized, so that edits
        // are bound to it.
        let known = self.with_database(|connection| database::known(connection, &path));
        let known = known.ok().flatten();
        let number = self.next_number;
        self.next_number += 1;
        let cancel = Arc::new(AtomicBool::new(false));
        self.reading += 1;
        thread::spawn({
            let (path, cancel, events) = (path.clone(), cancel.clone(), self.events.clone());
            move || {
                let file = fingerprint::recognize(&path, shown, known, &cancel);
                let _ = events.send(Event::Recognized(number, file.map_err(|e| e.to_string())));
            }
        });
        let load = Load {
            number,
            document,
            revision,
            path,
            cancel,
            running: true,
            file: None,
            recorded: false,
            waiting,
            seen: seen.unwrap_or_default(),
            review: Vec::new(),
        };
        self.loads.insert(document, load);
    }

    /// Ends the current load of a document. Edits that wait for it are kept
    /// until the file was read. If that already failed, they are returned.
    fn detach(&mut self, document: DocumentId) -> Vec<Vec<Change>> {
        let Some(load) = self.loads.remove(&document) else {
            return Vec::new();
        };
        if !load.running {
            return load.waiting;
        }
        if load.waiting.is_empty() {
            load.cancel.store(true, Ordering::Relaxed);
        } else {
            self.detached.push(load);
        }
        Vec::new()
    }

    fn recognized(&mut self, number: u64, file: std::result::Result<Fingerprint, String>) {
        self.reading -= 1;
        if let Some(index) = self.detached.iter().position(|load| load.number == number) {
            let load = self.detached.swap_remove(index);
            match file {
                Ok(file) => {
                    self.enqueue(file.hash, load.waiting);
                    self.store();
                }
                Err(message) => self.save_failed(message),
            }
            return;
        }
        let Some(load) = self.loads.values_mut().find(|load| load.number == number) else {
            return;
        };
        let (document, revision) = (load.document, load.revision);
        load.running = false;
        match file {
            Ok(file) => {
                load.file = Some(file);
                let waiting = std::mem::take(&mut load.waiting);
                if !waiting.is_empty() {
                    self.enqueue(file.hash, waiting);
                    self.store();
                }
                self.show(document);
            }
            Err(message) => {
                let waiting = !load.waiting.is_empty();
                self.answer(FromStore::LoadFailed {
                    document,
                    revision,
                    message: message.clone(),
                });
                if waiting {
                    self.save_failed(message);
                }
            }
        }
    }

    /// Answers a load whose content is recognized.
    fn show(&mut self, document: DocumentId) {
        let Some(load) = self.loads.get(&document) else {
            return;
        };
        let Some(file) = load.file else {
            return;
        };
        let revision = load.revision;
        let answer = match self.contents(document, &file) {
            Ok((annotations, review)) => FromStore::Loaded {
                document,
                revision,
                annotations,
                review,
            },
            Err(error) => FromStore::LoadFailed {
                document,
                revision,
                message: error.to_string(),
            },
        };
        self.answer(answer);
    }

    fn contents(
        &mut self,
        document: DocumentId,
        file: &Fingerprint,
    ) -> Result<(Vec<Annotation>, Vec<Annotation>)> {
        let old = match self.record(document) {
            Ok(old) => old,
            // A full or locked database can still be read.
            Err(_) => {
                let path = self.loads[&document].path.clone();
                let pending = self.pending();
                self.with_database(|connection| {
                    database::reviews(connection, &path, &file.hash, |hash| pending.contains(hash))
                })?
            }
        };
        let annotations = self.annotations(&file.hash)?;
        let mut review = Vec::new();
        let mut ids: HashSet<_> = annotations.iter().map(|a| a.id).collect();
        for old in &old {
            let old = self.annotations(old)?.into_iter();
            review.extend(old.filter(|a| ids.insert(a.id)));
        }
        if let Some(load) = self.loads.get_mut(&document) {
            load.review = old;
            load.seen = annotations.iter().map(|a| (a.id, a.clone())).collect();
        }
        Ok((annotations, review))
    }

    /// Records the content of a recognized document. Returns the old contents
    /// to review.
    fn record(&mut self, document: DocumentId) -> Result<Vec<Hash>> {
        let load = &self.loads[&document];
        let (path, file) = (load.path.clone(), load.file.ok_or("no content")?);
        let pending = self.pending();
        let old = self.with_database(|connection| {
            database::record(connection, &path, &file, |hash| pending.contains(hash))
        })?;
        if let Some(load) = self.loads.get_mut(&document) {
            load.recorded = true;
        }
        Ok(old)
    }

    fn pending(&self) -> Vec<Hash> {
        self.queue.iter().map(|(hash, _)| *hash).collect()
    }

    /// The stored annotations with the edits that still wait in the queue.
    fn annotations(&mut self, content: &Hash) -> Result<Vec<Annotation>> {
        let stored = self.with_database(|connection| database::annotations(connection, content))?;
        let mut all: BTreeMap<_, _> = stored.into_iter().map(|a| (a.id, a)).collect();
        let queued = self.queue.iter().filter(|(hash, _)| hash == content);
        for change in queued.flat_map(|(_, changes)| changes) {
            match database::merge(change, all.get(&change.0.id())) {
                None => {}
                Some(Edit::Put(annotation)) => drop(all.insert(annotation.id, annotation)),
                Some(Edit::Remove(id)) => drop(all.remove(&id)),
            }
        }
        let all = Annotations::new(all.into_values().collect());
        Ok(all.in_page_order().into_iter().cloned().collect())
    }

    fn save(&mut self, document: DocumentId, edits: Vec<Edit>) {
        let Some(load) = self.loads.get_mut(&document) else {
            return self.save_failed("the document is not loaded".into());
        };
        let mut changes = Vec::new();
        for edit in edits {
            let seen = match &edit {
                Edit::Put(new) => load.seen.insert(new.id, new.clone()),
                Edit::Remove(id) => load.seen.remove(id),
            };
            changes.push((edit, seen));
        }
        match load.file {
            Some(file) => self.enqueue(file.hash, vec![changes]),
            None if changes.is_empty() => {}
            None => load.waiting.push(changes),
        }
        self.store();
    }

    fn enqueue(&mut self, content: Hash, saves: Vec<Vec<Change>>) {
        let saves = saves.into_iter().filter(|edits| !edits.is_empty());
        self.queue.extend(saves.map(|edits| (content, edits)));
    }

    /// Writes the queue in order and stops at the first failure.
    fn flush(&mut self) -> Result<()> {
        while let Some((content, edits)) = self.queue.pop_front() {
            let saved =
                self.with_database(|connection| database::save(connection, &content, &edits));
            if let Err(error) = saved {
                self.queue.push_front((content, edits));
                return Err(error);
            }
        }
        Ok(())
    }

    /// Writes the queue and answers.
    fn store(&mut self) {
        if let Err(error) = self.flush() {
            return self.save_failed(error.to_string());
        }
        let mut waiting = self.waiting().peekable();
        if waiting.peek().is_none() {
            self.answer(FromStore::Saved);
        } else if waiting.any(|load| !load.running) {
            self.save_failed("the file could not be read".into());
        }
        // Otherwise the answer follows when the file was read.
    }

    fn waiting(&self) -> impl Iterator<Item = &Load> {
        let loads = self.loads.values().chain(&self.detached);
        loads.filter(|load| !load.waiting.is_empty())
    }

    fn save_failed(&self, message: String) {
        let queued = self.queue.iter().map(|(_, edits)| edits.len());
        let waiting = self.waiting().flat_map(|load| &load.waiting).map(Vec::len);
        self.answer(FromStore::SaveFailed {
            unsaved: queued.chain(waiting).sum(),
            message,
        });
    }

    fn review(&mut self, document: DocumentId, attach: bool) {
        let Some(load) = self.loads.get(&document) else {
            return;
        };
        let Some(file) = load.file else {
            return;
        };
        let (old, recorded) = (load.review.clone(), load.recorded);
        // Edits of the old content must move along.
        if !self.queue.is_empty() {
            self.store();
        }
        let decided = if self.queue.is_empty() {
            let recorded = if recorded {
                Ok(())
            } else {
                self.record(document).map(drop)
            };
            recorded.and_then(|()| {
                self.with_database(|connection| {
                    database::decide(connection, &old, &file.hash, attach)
                })
            })
        } else {
            Err("earlier changes are not saved yet".into())
        };
        if let Err(error) = &decided {
            self.save_failed(format!("the decision was not stored: {error}"));
        }
        // After a failure this asks again.
        self.show(document);
    }
}
