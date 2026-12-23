//! Notes and markup of a document, and the messages to the thread that stores them.
//!
//! Annotations are overlays. The PDF file is never changed.

use std::collections::BTreeMap;
use std::path::PathBuf;

use serde::{Deserialize, Serialize};

use crate::protocol::FileId;
use crate::{DocumentId, PageRect, Revision};

/// Chosen at random by the interface, so that two running readers do not collide.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
pub struct AnnotationId(pub u64);

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Kind {
    Highlight,
    Underline,
    StrikeOut,
    /// A note at a point of the page. Its only rectangle has no size.
    Point,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Ink {
    #[default]
    Yellow,
    Green,
    Blue,
    Pink,
    Orange,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Annotation {
    pub id: AnnotationId,
    pub page: u32,
    pub kind: Kind,
    pub ink: Ink,
    /// One for each line of marked text.
    pub rects: Vec<PageRect>,
    /// The marked text. Empty for a point.
    pub text: String,
    /// What the reader wrote. Every kind can have a note.
    pub note: String,
    /// Milliseconds since 1970.
    pub created: u64,
    pub modified: u64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum Edit {
    /// Adds an annotation or replaces the one with its ID.
    Put(Annotation),
    Remove(AnnotationId),
}

impl Edit {
    pub fn id(&self) -> AnnotationId {
        match self {
            Self::Put(annotation) => annotation.id,
            Self::Remove(id) => *id,
        }
    }
}

/// The annotations of an open document and their history.
#[derive(Clone, Debug, Default)]
pub struct Annotations {
    all: BTreeMap<AnnotationId, Annotation>,
    /// Each entry is one action, as the edits that take it back.
    undo: Vec<Vec<Edit>>,
    redo: Vec<Vec<Edit>>,
}

impl Annotations {
    pub fn new(annotations: Vec<Annotation>) -> Self {
        Self {
            all: annotations.into_iter().map(|a| (a.id, a)).collect(),
            ..Self::default()
        }
    }

    /// Keeps the history if these are the same annotations.
    pub fn reload(&mut self, annotations: Vec<Annotation>) {
        let new = Self::new(annotations);
        if new.all != self.all {
            *self = new;
        }
    }

    pub fn get(&self, id: AnnotationId) -> Option<&Annotation> {
        self.all.get(&id)
    }

    pub fn on_page(&self, page: u32) -> impl Iterator<Item = &Annotation> {
        self.all.values().filter(move |a| a.page == page)
    }

    /// From the first page to the last, and from top to bottom on each.
    pub fn in_page_order(&self) -> Vec<&Annotation> {
        let mut all: Vec<_> = self.all.values().collect();
        let place = |a: &Annotation| a.rects.first().map_or((0.0, 0.0), |r| (r.top, r.left));
        all.sort_by(|a, b| {
            let ((a_top, a_left), (b_top, b_left)) = (place(a), place(b));
            (a.page.cmp(&b.page))
                .then(a_top.total_cmp(&b_top))
                .then(a_left.total_cmp(&b_left))
        });
        all
    }

    pub fn can_undo(&self) -> bool {
        !self.undo.is_empty()
    }

    pub fn can_redo(&self) -> bool {
        !self.redo.is_empty()
    }

    /// Applies edits and returns the ones that take them back.
    fn change(&mut self, edits: &[Edit]) -> Vec<Edit> {
        let mut back = Vec::new();
        for edit in edits {
            let id = edit.id();
            let old = match edit {
                Edit::Put(annotation) => self.all.insert(id, annotation.clone()),
                Edit::Remove(_) => self.all.remove(&id),
            };
            match (old, edit) {
                (Some(old), _) => back.push(Edit::Put(old)),
                (None, Edit::Put(_)) => back.push(Edit::Remove(id)),
                (None, Edit::Remove(_)) => {}
            }
        }
        back.reverse();
        back
    }

    /// One action of the reader. Returns whether anything changed.
    pub fn edit(&mut self, edits: &[Edit]) -> bool {
        let same = |edit: &Edit| matches!(edit, Edit::Put(a) if self.all.get(&a.id) == Some(a));
        if edits.iter().all(same) {
            return false;
        }
        let back = self.change(edits);
        if back.is_empty() {
            return false;
        }
        self.undo.push(back);
        self.redo.clear();
        true
    }

    /// Returns the edits to store.
    pub fn undo(&mut self) -> Vec<Edit> {
        let edits = self.undo.pop().unwrap_or_default();
        if !edits.is_empty() {
            let back = self.change(&edits);
            self.redo.push(back);
        }
        edits
    }

    /// Returns the edits to store.
    pub fn redo(&mut self) -> Vec<Edit> {
        let edits = self.redo.pop().unwrap_or_default();
        if !edits.is_empty() {
            let back = self.change(&edits);
            self.undo.push(back);
        }
        edits
    }
}

/// Messages to the store. It works on its own thread and answers in any order.
#[derive(Clone, Debug, PartialEq)]
pub enum ToStore {
    /// Answered with `Loaded` or `LoadFailed`. The store reads the file to
    /// recognize its content, which takes a while for a large one.
    Load {
        document: DocumentId,
        revision: Revision,
        path: PathBuf,
        /// The file that is shown. The load fails if the path holds another one.
        file: FileId,
    },
    /// Edits belong to the content that `Load` recognized, even if the file
    /// changed since. They are one transaction. Answered with `Saved` or
    /// `SaveFailed`. Edits that fail stay in the store, in order, and are tried
    /// again with the next save. If another reader changed the same annotation
    /// since it was loaded here, both changes are kept.
    Save {
        document: DocumentId,
        edits: Vec<Edit>,
    },
    /// Tries the failed edits again. Answered like `Save`.
    Retry,
    /// Decides about `Loaded::review`. `attach` copies these annotations to the
    /// new content. The old content always keeps them, and the reader is not asked
    /// again for this pair. `Loaded` follows with all annotations, also after a
    /// failure, so nothing may be edited before it.
    Review { document: DocumentId, attach: bool },
    /// The document was closed. Failed edits are kept.
    Close { document: DocumentId },
}

#[derive(Clone, Debug, PartialEq)]
pub enum FromStore {
    Loaded {
        document: DocumentId,
        revision: Revision,
        annotations: Vec<Annotation>,
        /// Annotations of other content that was at the same path before. They
        /// may not fit this file, so the reader decides.
        review: Vec<Annotation>,
    },
    /// Annotations of this document cannot be shown or changed.
    LoadFailed {
        document: DocumentId,
        revision: Revision,
        message: String,
    },
    /// Everything sent so far is on the disk.
    Saved,
    SaveFailed {
        /// Edits that wait in the store.
        unsaved: usize,
        message: String,
    },
}

#[cfg(test)]
mod tests {
    use super::*;

    fn annotation(id: u64, page: u32, top: f32) -> Annotation {
        Annotation {
            id: AnnotationId(id),
            page,
            kind: Kind::Highlight,
            ink: Ink::Yellow,
            rects: vec![PageRect {
                left: 0.0,
                top,
                right: 10.0,
                bottom: top + 10.0,
            }],
            text: "text".into(),
            note: String::new(),
            created: 1,
            modified: 1,
        }
    }

    fn ids(annotations: &Annotations) -> Vec<u64> {
        let all = annotations.in_page_order();
        all.into_iter().map(|a| a.id.0).collect()
    }

    #[test]
    fn annotations_are_listed_in_page_order() {
        let all = vec![
            annotation(1, 2, 5.0),
            annotation(2, 0, 90.0),
            annotation(3, 0, 10.0),
        ];
        let annotations = Annotations::new(all);
        assert_eq!(ids(&annotations), [3, 2, 1]);
        assert_eq!(annotations.on_page(0).count(), 2);
    }

    #[test]
    fn one_action_is_undone_and_redone_as_a_whole() {
        let mut annotations = Annotations::new(vec![annotation(1, 0, 0.0)]);
        let mut changed = annotation(1, 0, 0.0);
        changed.note = "note".into();
        let edits = [
            Edit::Put(changed.clone()),
            Edit::Put(annotation(2, 1, 0.0)),
            Edit::Remove(AnnotationId(2)),
            Edit::Put(annotation(3, 1, 0.0)),
        ];
        assert!(annotations.edit(&edits));
        assert_eq!(ids(&annotations), [1, 3]);

        let stored = annotations.undo();
        assert_eq!(stored.last(), Some(&Edit::Put(annotation(1, 0, 0.0))));
        assert_eq!(ids(&annotations), [1]);
        assert_eq!(annotations.get(AnnotationId(1)).unwrap().note, "");
        assert!(!annotations.can_undo() && annotations.can_redo());

        annotations.redo();
        assert_eq!(ids(&annotations), [1, 3]);
        assert_eq!(annotations.get(AnnotationId(1)), Some(&changed));
        assert!(annotations.redo().is_empty());
    }

    #[test]
    fn a_new_action_ends_redo_and_an_empty_one_is_ignored() {
        let mut annotations = Annotations::new(vec![annotation(1, 0, 0.0)]);
        annotations.edit(&[Edit::Remove(AnnotationId(1))]);
        annotations.undo();
        assert!(!annotations.edit(&[]));
        assert!(!annotations.edit(&[Edit::Put(annotation(1, 0, 0.0))]));
        assert!(!annotations.edit(&[Edit::Remove(AnnotationId(9))]));
        assert!(annotations.can_redo());
        annotations.edit(&[Edit::Put(annotation(2, 0, 0.0))]);
        assert!(!annotations.can_redo());
    }
}
