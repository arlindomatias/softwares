//! A store in memory, for tests, live checks and benchmarks.
//!
//! The name of a file decides what goes wrong: "replaced" has three notes of an
//! earlier version, "many" has 5000 notes, "slow" loads for two seconds, "locked"
//! fails to load once, and edits of "full" are never saved.

use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread;
use std::time::Duration;

use reader_core::annotations::{Annotation, AnnotationId, Edit, FromStore, Ink, Kind, ToStore};
use reader_core::{DocumentId, PageRect, Revision};
use reader_store::Store;

/// Switches for tests.
#[derive(Default)]
pub struct Faults {
    pub saves: AtomicBool,
    pub loads: AtomicBool,
    pub reviews: AtomicBool,
    /// Nothing is answered while this is set.
    pub hold: AtomicBool,
}

#[derive(Default)]
struct Files {
    notes: HashMap<PathBuf, Vec<Annotation>>,
    open: HashMap<DocumentId, (Revision, PathBuf)>,
    /// Files whose earlier notes were kept separate or attached.
    decided: HashSet<PathBuf>,
    locked: HashSet<PathBuf>,
    waiting: Vec<(PathBuf, Edit)>,
}

pub fn start() -> (Store, Arc<Faults>) {
    let (sender, requests) = channel();
    let (answers, receiver) = channel();
    let faults = Arc::new(Faults::default());
    let shared = Arc::clone(&faults);
    let thread = thread::spawn(move || serve(&requests, &answers, &shared));
    let store = Store {
        sender,
        receiver,
        thread,
    };
    (store, faults)
}

fn serve(requests: &Receiver<ToStore>, answers: &Sender<FromStore>, faults: &Faults) {
    let mut files = Files::default();
    for request in requests {
        while faults.hold.load(Ordering::Relaxed) {
            thread::sleep(Duration::from_millis(1));
        }
        for answer in files.answer(request, faults) {
            let _ = answers.send(answer);
        }
    }
}

fn named(path: &Path, name: &str) -> bool {
    path.file_stem()
        .is_some_and(|stem| stem.to_string_lossy().contains(name))
}

impl Files {
    fn answer(&mut self, request: ToStore, faults: &Faults) -> Vec<FromStore> {
        match request {
            ToStore::Load {
                document,
                revision,
                path,
            } => {
                if named(&path, "slow") {
                    thread::sleep(Duration::from_secs(2));
                }
                let locked = named(&path, "locked") && self.locked.insert(path.clone());
                if locked || faults.loads.load(Ordering::Relaxed) {
                    return vec![FromStore::LoadFailed {
                        document,
                        revision,
                        message: "database is locked".into(),
                    }];
                }
                if named(&path, "many") && !self.notes.contains_key(&path) {
                    self.notes.insert(path.clone(), many());
                }
                self.open.insert(document, (revision, path));
                self.loaded(document).into_iter().collect()
            }
            ToStore::Save { document, edits } => {
                if let Some((_, path)) = self.open.get(&document) {
                    let edits = edits.into_iter().map(|edit| (path.clone(), edit));
                    self.waiting.extend(edits);
                }
                vec![self.save(faults)]
            }
            ToStore::Retry => vec![self.save(faults)],
            ToStore::Review { document, attach } => {
                if faults.reviews.load(Ordering::Relaxed) {
                    let failed = FromStore::SaveFailed {
                        unsaved: self.waiting.len(),
                        message: "database is locked".into(),
                    };
                    return [failed].into_iter().chain(self.loaded(document)).collect();
                }
                let Some((_, path)) = self.open.get(&document) else {
                    return Vec::new();
                };
                self.decided.insert(path.clone());
                if !attach {
                    return Vec::new();
                }
                self.notes
                    .entry(path.clone())
                    .or_default()
                    .extend(earlier());
                self.loaded(document).into_iter().collect()
            }
            ToStore::Close { document } => {
                self.open.remove(&document);
                Vec::new()
            }
        }
    }

    fn loaded(&self, document: DocumentId) -> Option<FromStore> {
        let (revision, path) = self.open.get(&document)?;
        let mut annotations = self.notes.get(path).cloned().unwrap_or_default();
        for (file, edit) in &self.waiting {
            if file == path {
                change(&mut annotations, edit.clone());
            }
        }
        let review = named(path, "replaced") && !self.decided.contains(path);
        Some(FromStore::Loaded {
            document,
            revision: *revision,
            annotations,
            review: if review { earlier() } else { Vec::new() },
        })
    }

    fn save(&mut self, faults: &Faults) -> FromStore {
        let full = self.waiting.iter().any(|(path, _)| named(path, "full"));
        if full || faults.saves.load(Ordering::Relaxed) {
            return FromStore::SaveFailed {
                unsaved: self.waiting.len(),
                message: "database or disk is full".into(),
            };
        }
        for (path, edit) in self.waiting.drain(..) {
            change(self.notes.entry(path).or_default(), edit);
        }
        FromStore::Saved
    }
}

fn change(annotations: &mut Vec<Annotation>, edit: Edit) {
    annotations.retain(|a| a.id != edit.id());
    if let Edit::Put(annotation) = edit {
        annotations.push(annotation);
    }
}

fn annotation(id: u64, page: u32, line: u32, kind: Kind, note: &str) -> Annotation {
    let top = 200.0 + 16.0 * line as f32;
    Annotation {
        id: AnnotationId(id),
        page,
        kind,
        ink: [Ink::Yellow, Ink::Green, Ink::Blue, Ink::Pink, Ink::Orange][id as usize % 5],
        rects: vec![PageRect {
            left: 72.0,
            top,
            right: 72.0 + 150.0,
            bottom: top + 9.0,
        }],
        text: "text of an annotation".into(),
        note: note.into(),
        created: 1,
        modified: 1,
    }
}

fn earlier() -> Vec<Annotation> {
    vec![
        annotation(1, 0, 0, Kind::Highlight, "An earlier note"),
        annotation(2, 0, 3, Kind::Underline, ""),
        annotation(3, 2, 5, Kind::StrikeOut, "Check this again"),
    ]
}

fn many() -> Vec<Annotation> {
    let kinds = [Kind::Highlight, Kind::Underline, Kind::StrikeOut];
    let line = |id: u32| annotation(id.into(), id / 24, id % 24, kinds[id as usize % 3], "");
    (0..5000).map(line).collect()
}
