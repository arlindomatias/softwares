//! The selected text, the annotations and what the store keeps of them. These
//! parts of the shared state change only through `State`.

use std::hash::{BuildHasher, Hasher, RandomState};
use std::sync::mpsc::Sender;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use eframe::egui::Pos2;
use reader_core::annotations::{Annotation, AnnotationId, Edit, FromStore, Ink, Kind, ToStore};
use reader_core::protocol::{FileId, Glyph};
use reader_core::selection::{self, Selection};
use reader_core::workspace::{Command, Document, Effect};
use reader_core::{Destination, DocumentId, PageRect, Revision, SubtabId, ViewerId};

use crate::state::{State, page_label};

/// Quitting shows that it waits for the store after this time.
pub const PATIENCE: Duration = Duration::from_millis(300);
/// The longest time that typed text exists only in memory.
pub const AUTOSAVE: Duration = Duration::from_millis(1500);
const STORE_LOST: &str = "The notes storage stopped. Restart the reader.";

/// The notes of an open document. They exist from the moment the store is asked.
#[derive(Default)]
pub struct Notes {
    /// In page order, to find the ones of a page or a row fast.
    pub order: Vec<(u32, AnnotationId)>,
    /// Why they could not be loaded.
    pub error: Option<String>,
    /// Notes of an earlier version of the file that wait for a decision.
    pub review: Vec<Annotation>,
    /// The store works on the decision and then sends all notes again.
    pub deciding: bool,
    /// The file that the worker opened.
    pub file: FileId,
}

impl Notes {
    pub fn on_page(&self, page: u32) -> &[(u32, AnnotationId)] {
        let start = self.order.partition_point(|(p, _)| *p < page);
        let end = self.order.partition_point(|(p, _)| *p <= page);
        &self.order[start..end]
    }
}

/// A note that is being written, and where it belongs.
pub struct Draft {
    pub document: DocumentId,
    pub id: AnnotationId,
    pub text: String,
    /// When it got its first letter that is not stored.
    pub changed: Option<Instant>,
    /// The text that was stored while it was written.
    pub stored: Option<String>,
}

/// The selection that the panel shows.
pub struct Excerpt {
    pub document: DocumentId,
    pub subtab: SubtabId,
    pub selection: Selection,
    pub text: String,
    /// The worker sent the text of every page.
    pub complete: bool,
}

pub struct Saving {
    /// `None` after the reader quit.
    sender: Option<Sender<ToStore>>,
    /// Edits were sent and no answer came since. One answer can cover several
    /// saves, and it can be older than the last one.
    pub waiting: bool,
    /// The number of edits that are not on the disk, and why.
    pub failed: Option<(usize, String)>,
    /// The store thread ended. Nothing can be saved any more.
    pub lost: bool,
}

impl Saving {
    pub fn new(sender: Sender<ToStore>) -> Self {
        Self {
            sender: Some(sender),
            waiting: false,
            failed: None,
            lost: false,
        }
    }

    fn send(&self, message: ToStore) -> bool {
        let sender = self.sender.as_ref();
        sender.is_some_and(|sender| sender.send(message).is_ok())
    }

    fn save(&mut self, document: DocumentId, edits: Vec<Edit>) {
        let count = edits.len();
        if self.send(ToStore::Save { document, edits }) {
            self.waiting = true;
        } else {
            self.lose(count);
        }
    }

    fn lose(&mut self, count: usize) {
        let unsaved = self.failed.as_ref().map_or(0, |(unsaved, _)| *unsaved);
        self.failed = Some((unsaved + count, STORE_LOST.into()));
    }
}

/// The reader wants to quit, but some edits are not on the disk yet.
pub struct Leaving {
    pub since: Instant,
    retried: bool,
    /// Saving failed again, so the reader decides.
    pub asking: bool,
}

/// Whether a command ends the note that is being written.
fn ends_draft(command: &Command) -> bool {
    matches!(
        command,
        Command::Annotate { .. }
            | Command::Undo(_)
            | Command::Redo(_)
            | Command::CloseSubtab(_)
            | Command::CloseDocument(_)
            | Command::CloseViewer(_)
            | Command::ClosePanel
            | Command::Quit
    )
}

fn now() -> u64 {
    let time = SystemTime::now().duration_since(UNIX_EPOCH);
    time.unwrap_or_default().as_millis() as u64
}

/// The standard library seeds each hasher at random.
fn new_id() -> AnnotationId {
    AnnotationId(RandomState::new().build_hasher().finish())
}

/// A different color for each kind. Yellow lines are hard to see on paper.
fn first_ink(kind: Kind) -> Ink {
    match kind {
        Kind::Highlight | Kind::Point => Ink::Yellow,
        Kind::Underline => Ink::Blue,
        Kind::StrikeOut => Ink::Pink,
    }
}

/// "p. 12" or "pp. ii–3", with printed labels.
pub fn pages_label(document: &Document, first: u32, last: u32) -> String {
    let label = page_label(document, first);
    if first == last {
        return format!("p. {label}");
    }
    format!("pp. {label}\u{2013}{}", page_label(document, last))
}

impl State {
    pub fn apply(&mut self, command: Command) -> Vec<Effect> {
        let mut effects = if ends_draft(&command) {
            self.finish_note()
        } else {
            Vec::new()
        };
        effects.extend(self.apply_now(command));
        effects
    }

    /// Does the part of a command's effects that concerns the notes.
    pub fn note_effects(&mut self, effects: &mut Vec<Effect>) {
        for effect in &*effects {
            if let Effect::SaveAnnotations { document, edits } = effect {
                self.saving.save(*document, edits.clone());
                self.sort_notes(*document);
            }
        }
        if let Some(quit) = effects.iter().position(|e| *e == Effect::Quit) {
            effects.remove(quit);
            self.leaving = Some(Leaving {
                since: Instant::now(),
                retried: false,
                asking: false,
            });
            effects.extend(self.leave());
        }
    }

    fn sort_notes(&mut self, id: DocumentId) {
        let document = self.workspace.documents.get(&id);
        let annotations = document.and_then(|d| d.annotations.as_ref());
        if let (Some(annotations), Some(notes)) = (annotations, self.notes.get_mut(&id)) {
            let order = annotations.in_page_order().into_iter();
            notes.order = order.map(|a| (a.page, a.id)).collect();
        }
    }

    pub fn annotation(&self, document: DocumentId, id: AnnotationId) -> Option<&Annotation> {
        let document = self.workspace.documents.get(&document)?;
        document.annotations.as_ref()?.get(id)
    }

    /// The error says why the annotations cannot be changed.
    pub fn can_annotate(&self, document: DocumentId) -> Result<(), &'static str> {
        let Some(notes) = self.notes.get(&document) else {
            return Err("The document is not open yet.");
        };
        if notes.error.is_some() {
            return Err("The notes could not be loaded.");
        }
        if notes.deciding {
            return Err("The decision about the earlier notes is being stored.");
        }
        let document = self.workspace.documents.get(&document);
        match document.is_some_and(|d| d.annotations.is_some()) {
            true => Ok(()),
            false => Err("The notes are loading."),
        }
    }

    // Selected text

    pub fn glyphs(&self, document: DocumentId, page: u32) -> Option<&[Glyph]> {
        let revision = self.workspace.documents.get(&document)?.revision;
        self.texts.get(&(document, revision, page))?.as_deref()
    }

    /// The text of a selection, and whether the worker sent all of it.
    pub fn text_of(&self, document: DocumentId, selected: Selection) -> (String, bool) {
        let mut complete = true;
        let mut pages = Vec::new();
        for page in selected.pages() {
            let Some(glyphs) = self.glyphs(document, page) else {
                complete = false;
                continue;
            };
            let text = selection::text(glyphs, selected.on_page(page, glyphs.len()));
            if !text.trim_end().is_empty() {
                pages.push(text.trim_end().to_owned());
            }
        }
        (pages.join("\n"), complete)
    }

    /// The excerpt changes when a selection ends, not while it is dragged.
    pub fn update_excerpt(&mut self, viewer: Option<ViewerId>) {
        let shown = viewer.and_then(|id| {
            let subtab = self.workspace.viewers.get(&id)?.subtab?;
            let (shown, _) = self.workspace.view(id)?;
            Some((subtab, shown.document, shown.selection))
        });
        let Some((subtab, document, selection)) = shown else {
            self.excerpt = None;
            return;
        };
        if self.selecting == viewer {
            self.excerpt.take_if(|excerpt| excerpt.subtab != subtab);
            return;
        }
        let Some(selection) = selection else {
            self.excerpt = None;
            return;
        };
        let same = |e: &Excerpt| e.complete && (e.subtab, e.selection) == (subtab, selection);
        if self.excerpt.as_ref().is_some_and(same) {
            return;
        }
        let (text, complete) = self.text_of(document, selection);
        self.excerpt = Some(Excerpt {
            document,
            subtab,
            selection,
            text,
            complete,
        });
    }

    pub fn selection_ended(&mut self, viewer: ViewerId) -> Vec<Effect> {
        self.selecting = None;
        let view = self.workspace.view(viewer);
        if view.is_some_and(|(subtab, _)| subtab.selection.is_some()) {
            return self.choose(None, None);
        }
        vec![Effect::RepaintPanel]
    }

    // Annotations

    /// Marks the selected text, with one annotation for each page. Returns the
    /// first one. Text that has the same mark keeps it.
    pub fn mark(
        &mut self,
        document: DocumentId,
        selected: Selection,
        kind: Kind,
    ) -> (Vec<Effect>, Option<AnnotationId>) {
        let (mut edits, mut first) = (Vec::new(), None);
        let time = now();
        let opened = self.workspace.documents.get(&document);
        let protected = opened.is_some_and(|opened| opened.protected);
        for page in selected.pages() {
            let Some(glyphs) = self.glyphs(document, page) else {
                return (Vec::new(), None);
            };
            let range = selected.on_page(page, glyphs.len());
            let rects = selection::rects(glyphs, range.clone());
            if rects.is_empty() {
                continue;
            }
            let there = self.notes.get(&document).map(|notes| notes.on_page(page));
            let same = there.unwrap_or_default().iter().find(|(_, id)| {
                let annotation = self.annotation(document, *id);
                annotation.is_some_and(|a| a.kind == kind && a.rects == rects)
            });
            if let Some((_, id)) = same {
                first.get_or_insert(*id);
                continue;
            }
            let id = new_id();
            first.get_or_insert(id);
            edits.push(Edit::Put(Annotation {
                id,
                page,
                kind,
                ink: first_ink(kind),
                rects,
                // Notes are stored, and a protected text must not be.
                text: if protected {
                    String::new()
                } else {
                    selection::text(glyphs, range).trim().to_owned()
                },
                note: String::new(),
                created: time,
                modified: time,
            }));
        }
        (self.apply(Command::Annotate { document, edits }), first)
    }

    /// `point` is in points, before `Rotation`.
    pub fn add_point(
        &mut self,
        document: DocumentId,
        (page, point): (u32, Pos2),
    ) -> (Vec<Effect>, Option<AnnotationId>) {
        let (id, time) = (new_id(), now());
        let edits = vec![Edit::Put(Annotation {
            id,
            page,
            kind: Kind::Point,
            ink: first_ink(Kind::Point),
            rects: vec![PageRect {
                left: point.x,
                top: point.y,
                right: point.x,
                bottom: point.y,
            }],
            text: String::new(),
            note: String::new(),
            created: time,
            modified: time,
        })];
        (self.apply(Command::Annotate { document, edits }), Some(id))
    }

    /// Shows an annotation in the panel while `viewer` keeps its subtab. This ends
    /// the note being written.
    pub fn choose(
        &mut self,
        viewer: Option<ViewerId>,
        chosen: Option<(DocumentId, AnnotationId)>,
    ) -> Vec<Effect> {
        let viewer = viewer.and_then(|id| self.workspace.viewers.get(&id));
        self.chosen_subtab = viewer.and_then(|viewer| viewer.subtab);
        let mut effects = self.finish_note();
        let old = std::mem::replace(&mut self.chosen, chosen);
        if old != chosen {
            for (document, _) in old.into_iter().chain(chosen) {
                let viewers = self.workspace.viewers_of(document).into_iter();
                effects.extend(viewers.map(Effect::RepaintViewer));
            }
        }
        effects.push(Effect::RepaintPanel);
        effects
    }

    /// The chosen annotation, if a viewer shows the subtab where it was chosen.
    pub fn chosen_in(&self, viewer: Option<ViewerId>) -> Option<(DocumentId, &Annotation)> {
        let (document, id) = self.chosen?;
        let subtab = self.workspace.viewers.get(&viewer?)?.subtab?;
        let annotation = self.annotation(document, id)?;
        (self.chosen_subtab == Some(subtab)).then_some((document, annotation))
    }

    /// Chooses an annotation and scrolls to it if needed.
    pub fn show_annotation(
        &mut self,
        viewer: ViewerId,
        document: DocumentId,
        id: AnnotationId,
    ) -> Vec<Effect> {
        let shown = self.workspace.view(viewer);
        if shown.is_none_or(|(subtab, _)| subtab.document != document) {
            return Vec::new();
        }
        let Some(annotation) = self.annotation(document, id) else {
            return Vec::new();
        };
        let (page, rect) = (annotation.page, annotation.rects.first().copied());
        let mut effects = self.choose(Some(viewer), Some((document, id)));
        effects.extend(match rect {
            Some(rect) => self.reveal(viewer, page, rect),
            None => self.apply(Command::GoTo {
                viewer,
                destination: Destination { page, top: None },
            }),
        });
        effects
    }

    /// Stores the note that is being written.
    pub fn finish_note(&mut self) -> Vec<Effect> {
        let Some(draft) = self.draft.take() else {
            return Vec::new();
        };
        if self.can_annotate(draft.document).is_err() {
            // It waits, unless the document is gone.
            if self.workspace.documents.contains_key(&draft.document) {
                self.draft = Some(draft);
            }
            return Vec::new();
        }
        let old = self.annotation(draft.document, draft.id).cloned();
        if let (Some(old), Some(stored)) = (old, &draft.stored)
            && old.note == draft.text
            && *stored != draft.text
        {
            // Nothing changed in the end, but the store has another text.
            self.saving.save(draft.document, vec![Edit::Put(old)]);
        }
        self.change_annotation(draft.document, draft.id, |a| a.note = draft.text)
    }

    /// Stores the text that is being written. It becomes one step to undo when it
    /// is finished. Returns when to call this again.
    pub fn autosave(&mut self) -> Option<Duration> {
        let draft = self.draft.as_ref()?;
        let wait = AUTOSAVE.saturating_sub(draft.changed?.elapsed());
        if !wait.is_zero() {
            return Some(wait);
        }
        // Failed edits wait for the reader, who sees the message.
        if self.can_annotate(draft.document).is_err() || self.saving.failed.is_some() {
            return Some(AUTOSAVE);
        }
        let (document, id) = (draft.document, draft.id);
        let mut new = self.annotation(document, id)?.clone();
        let draft = self.draft.as_mut()?;
        draft.changed = None;
        draft.stored = Some(draft.text.clone());
        new.note.clone_from(&draft.text);
        new.modified = now();
        self.saving.save(document, vec![Edit::Put(new)]);
        None
    }

    pub fn set_ink(&mut self, document: DocumentId, id: AnnotationId, ink: Ink) -> Vec<Effect> {
        let mut effects = self.finish_note();
        effects.extend(self.change_annotation(document, id, |a| a.ink = ink));
        effects
    }

    fn change_annotation(
        &mut self,
        document: DocumentId,
        id: AnnotationId,
        change: impl FnOnce(&mut Annotation),
    ) -> Vec<Effect> {
        let Some(old) = self.annotation(document, id) else {
            return Vec::new();
        };
        let mut new = old.clone();
        change(&mut new);
        if new == *old {
            return Vec::new();
        }
        new.modified = now();
        let edits = vec![Edit::Put(new)];
        self.apply_now(Command::Annotate { document, edits })
    }

    pub fn delete(&mut self, document: DocumentId, id: AnnotationId) -> Vec<Effect> {
        let edits = vec![Edit::Remove(id)];
        self.apply(Command::Annotate { document, edits })
    }

    // The store

    pub fn load_notes(&mut self, document: DocumentId) -> Vec<Effect> {
        let Some(opened) = self.workspace.documents.get(&document) else {
            return Vec::new();
        };
        let sent = self.saving.send(ToStore::Load {
            document,
            revision: opened.revision,
            path: opened.path.clone(),
            file: self.notes.entry(document).or_default().file,
        });
        let notes = self.notes.entry(document).or_default();
        notes.error = (!sent).then(|| STORE_LOST.into());
        vec![Effect::RepaintPanel]
    }

    pub fn close_notes(&mut self, document: DocumentId) {
        if self.notes.remove(&document).is_some() {
            self.saving.send(ToStore::Close { document });
        }
        self.chosen.take_if(|(id, _)| *id == document);
        self.draft.take_if(|draft| draft.document == document);
        self.excerpt.take_if(|excerpt| excerpt.document == document);
        let translated = self.translator.current.as_ref();
        if translated.is_some_and(|current| current.document == document) {
            self.translator.stop();
        }
    }

    /// Decides about the notes of an earlier version of the file. When the store
    /// fails, it sends them again.
    pub fn review(&mut self, document: DocumentId, attach: bool) -> Vec<Effect> {
        let mut effects = self.finish_note();
        if let Some(notes) = self.notes.get_mut(&document)
            && !notes.review.is_empty()
            && self.saving.send(ToStore::Review { document, attach })
        {
            notes.review.clear();
            notes.deciding = true;
        }
        effects.push(Effect::RepaintPanel);
        effects
    }

    pub fn retry_save(&mut self) -> Vec<Effect> {
        self.saving.waiting |= self.saving.send(ToStore::Retry);
        vec![Effect::RepaintPanel]
    }

    pub fn receive_store(&mut self, message: FromStore) -> Vec<Effect> {
        let mut effects = Vec::new();
        match message {
            FromStore::Loaded {
                document,
                revision,
                annotations,
                review,
            } => {
                let Some(notes) = self.current_notes(document, revision) else {
                    return Vec::new();
                };
                *notes = Notes {
                    review,
                    file: notes.file,
                    ..Notes::default()
                };
                effects = self.apply_now(Command::AnnotationsLoaded {
                    document,
                    revision,
                    annotations,
                });
                self.sort_notes(document);
            }
            FromStore::LoadFailed {
                document,
                revision,
                message,
            } => {
                let Some(notes) = self.current_notes(document, revision) else {
                    return Vec::new();
                };
                notes.error = Some(message);
                notes.deciding = false;
            }
            FromStore::Saved => {
                self.saving.waiting = false;
                self.saving.failed = None;
            }
            // A decision about earlier notes failed and no edit waits.
            FromStore::SaveFailed {
                unsaved: 0,
                message,
            } => {
                self.saving.waiting = false;
                self.saving.failed = None;
                self.error = Some(format!("The earlier notes were not changed: {message}"));
            }
            FromStore::SaveFailed { unsaved, message } => {
                self.saving.waiting = false;
                self.saving.failed = Some((unsaved, message));
            }
        }
        effects.push(Effect::RepaintPanel);
        effects.extend(self.leave());
        effects
    }

    fn current_notes(&mut self, id: DocumentId, revision: Revision) -> Option<&mut Notes> {
        let document = self.workspace.documents.get(&id)?;
        let current = document.revision == revision;
        self.notes.get_mut(&id).filter(|_| current)
    }

    pub fn store_lost(&mut self) -> Vec<Effect> {
        self.saving.lost = true;
        if std::mem::take(&mut self.saving.waiting) {
            self.saving.lose(1);
        }
        for (id, notes) in &mut self.notes {
            let document = self.workspace.documents.get(id);
            if notes.deciding || document.is_some_and(|d| d.annotations.is_none()) {
                notes.error = Some(STORE_LOST.into());
                notes.deciding = false;
            }
        }
        let mut effects = vec![Effect::RepaintPanel];
        effects.extend(self.leave());
        effects
    }

    /// Lets the store thread write everything and end. Closed documents do not
    /// keep it busy with files that it still reads.
    pub fn close_store(&mut self) {
        for document in std::mem::take(&mut self.notes).into_keys() {
            self.saving.send(ToStore::Close { document });
        }
        self.saving.sender = None;
    }

    // Quitting

    /// Goes on with quitting. Failed edits are tried once more before the reader
    /// is asked.
    fn leave(&mut self) -> Vec<Effect> {
        if self.leaving.is_none() {
            return Vec::new();
        }
        let mut effects = self.finish_note();
        let Some(leaving) = &mut self.leaving else {
            return effects;
        };
        if self.saving.waiting || self.draft.is_some() {
            effects.push(Effect::RepaintPanel);
        } else if self.saving.failed.is_none() {
            self.leaving = None;
            effects.push(Effect::Quit);
        } else if !leaving.retried && !self.saving.lost {
            leaving.retried = true;
            effects.extend(self.retry_save());
        } else {
            leaving.asking = true;
            effects.extend(self.workspace.apply(Command::ShowPanel));
        }
        effects
    }

    /// The answer of the reader while `leaving` waits or asks.
    pub fn quit_anyway(&mut self, quit: bool) -> Vec<Effect> {
        self.leaving = None;
        vec![if quit {
            Effect::Quit
        } else {
            Effect::RepaintPanel
        }]
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn new_ids_differ() {
        let ids: HashSet<_> = (0..1000).map(|_| new_id()).collect();
        assert_eq!(ids.len(), 1000);
    }

    #[test]
    fn the_notes_of_a_page_are_found_in_the_order() {
        let order = [(0, 5), (2, 1), (2, 9), (7, 3)];
        let notes = Notes {
            order: order.map(|(page, id)| (page, AnnotationId(id))).into(),
            ..Notes::default()
        };
        assert_eq!(notes.on_page(2).len(), 2);
        assert_eq!(notes.on_page(2)[0].1, AnnotationId(1));
        assert!(notes.on_page(1).is_empty() && notes.on_page(8).is_empty());
    }
}
