//! Documents, subtabs and viewers, and the commands that change them.
//!
//! Every viewer command names its viewer. The interface captures the target when
//! the action starts, so a later focus change cannot redirect it.

use std::collections::BTreeMap;
use std::path::PathBuf;

use crate::layout::{Anchor, Layout};
use crate::protocol::OpenError;
use crate::{DocumentId, PageSize, Revision, SubtabId, ViewerId};

pub const MIN_ZOOM: f64 = 0.1;
pub const MAX_ZOOM: f64 = 16.0;

/// Logical pixels per point at 100% zoom.
pub const PIXELS_PER_POINT: f64 = 96.0 / 72.0;

#[derive(Clone, Debug)]
pub enum DocumentState {
    Loading,
    Ready(Layout),
    Failed(OpenError),
}

#[derive(Clone, Debug)]
pub struct Document {
    pub path: PathBuf,
    pub revision: Revision,
    pub state: DocumentState,
}

#[derive(Clone, Debug)]
pub struct Subtab {
    pub document: DocumentId,
    /// The document position at the top left of the viewer.
    pub anchor: Anchor,
    pub zoom: f64,
}

#[derive(Clone, Debug, Default)]
pub struct Viewer {
    pub subtab: Option<SubtabId>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Command {
    /// `path` must be canonical. The same path reuses its document.
    Open {
        viewer: ViewerId,
        path: PathBuf,
    },
    /// Worker answers. Obsolete revisions are ignored.
    Opened {
        document: DocumentId,
        revision: Revision,
        pages: Vec<PageSize>,
    },
    OpenFailed {
        document: DocumentId,
        revision: Revision,
        error: OpenError,
    },
    /// Zero-based page index, limited to the document.
    GoToPage {
        viewer: ViewerId,
        page: u32,
    },
    NextPage(ViewerId),
    PreviousPage(ViewerId),
    /// Points, positive to the right and down.
    ScrollBy {
        viewer: ViewerId,
        dx: f64,
        dy: f64,
    },
    SetZoom {
        viewer: ViewerId,
        zoom: f64,
    },
    FocusViewer(ViewerId),
    OpenViewer,
    CloseViewer(ViewerId),
    ShowPanel,
    /// The panel hides while a viewer is open. Otherwise the application quits.
    ClosePanel,
    Quit,
}

/// Work the caller must do after a command.
#[derive(Clone, Debug, PartialEq)]
pub enum Effect {
    /// Ask the worker to open the file.
    LoadDocument {
        document: DocumentId,
        revision: Revision,
        path: PathBuf,
    },
    RepaintViewer(ViewerId),
    RepaintPanel,
    Quit,
}

#[derive(Debug)]
pub struct Workspace {
    pub documents: BTreeMap<DocumentId, Document>,
    pub subtabs: BTreeMap<SubtabId, Subtab>,
    pub viewers: BTreeMap<ViewerId, Viewer>,
    pub panel_visible: bool,
    /// Open viewers, most recently used last. The last one is the target.
    recent: Vec<ViewerId>,
    next_id: u64,
}

impl Default for Workspace {
    fn default() -> Self {
        Self::new()
    }
}

impl Workspace {
    /// Starts with the panel and one empty viewer.
    pub fn new() -> Self {
        let mut workspace = Self {
            documents: BTreeMap::new(),
            subtabs: BTreeMap::new(),
            viewers: BTreeMap::new(),
            panel_visible: true,
            recent: Vec::new(),
            next_id: 1,
        };
        workspace.apply(Command::OpenViewer);
        workspace
    }

    pub fn target(&self) -> Option<ViewerId> {
        self.recent.last().copied()
    }

    /// The subtab shown in a viewer and its document.
    pub fn view(&self, viewer: ViewerId) -> Option<(&Subtab, &Document)> {
        let subtab = self.subtabs.get(&self.viewers.get(&viewer)?.subtab?)?;
        Some((subtab, self.documents.get(&subtab.document)?))
    }

    pub fn apply(&mut self, command: Command) -> Vec<Effect> {
        match command {
            Command::Open { viewer, path } => self.open(viewer, path),
            Command::Opened {
                document,
                revision,
                pages,
            } => self.finish_open(document, revision, DocumentState::Ready(Layout::new(pages))),
            Command::OpenFailed {
                document,
                revision,
                error,
            } => self.finish_open(document, revision, DocumentState::Failed(error)),
            Command::GoToPage { viewer, page } => {
                self.move_view(viewer, |layout, _| page_anchor(layout, page))
            }
            Command::NextPage(viewer) => self.move_view(viewer, |layout, anchor| {
                let next = anchor.page.saturating_add(1);
                if next as usize >= layout.pages().len() {
                    return anchor;
                }
                page_anchor(layout, next)
            }),
            Command::PreviousPage(viewer) => self.move_view(viewer, |layout, anchor| {
                page_anchor(layout, anchor.page.saturating_sub(1))
            }),
            Command::ScrollBy { viewer, dx, dy } => self.move_view(viewer, |layout, anchor| {
                layout.anchor_at(anchor.x + dx, layout.offset(anchor) + dy)
            }),
            Command::SetZoom { viewer, zoom } => {
                let Some(subtab) = self.subtab_mut(viewer) else {
                    return Vec::new();
                };
                subtab.zoom = zoom.clamp(MIN_ZOOM, MAX_ZOOM);
                vec![Effect::RepaintViewer(viewer), Effect::RepaintPanel]
            }
            Command::FocusViewer(viewer) => {
                if !self.viewers.contains_key(&viewer) || self.target() == Some(viewer) {
                    return Vec::new();
                }
                self.focus(viewer);
                vec![Effect::RepaintPanel]
            }
            Command::OpenViewer => {
                let viewer = ViewerId(self.new_id());
                self.viewers.insert(viewer, Viewer::default());
                self.focus(viewer);
                vec![Effect::RepaintViewer(viewer), Effect::RepaintPanel]
            }
            Command::CloseViewer(viewer) => {
                self.viewers.remove(&viewer);
                self.recent.retain(|v| *v != viewer);
                if self.viewers.is_empty() {
                    self.panel_visible = true;
                }
                vec![Effect::RepaintPanel]
            }
            Command::ShowPanel => {
                self.panel_visible = true;
                vec![Effect::RepaintPanel]
            }
            Command::ClosePanel => {
                if self.viewers.is_empty() {
                    return vec![Effect::Quit];
                }
                self.panel_visible = false;
                vec![Effect::RepaintPanel]
            }
            Command::Quit => vec![Effect::Quit],
        }
    }

    fn open(&mut self, viewer: ViewerId, path: PathBuf) -> Vec<Effect> {
        if !self.viewers.contains_key(&viewer) {
            return Vec::new();
        }
        let existing = self
            .documents
            .iter()
            .find(|(_, document)| document.path == path)
            .map(|(id, _)| *id);
        if let Some(document) = existing {
            return self.show_document(viewer, document);
        }
        let document = DocumentId(self.new_id());
        let subtab = SubtabId(self.new_id());
        let revision = Revision(1);
        self.documents.insert(
            document,
            Document {
                path: path.clone(),
                revision,
                state: DocumentState::Loading,
            },
        );
        self.subtabs.insert(
            subtab,
            Subtab {
                document,
                anchor: Anchor::page_top(0),
                zoom: 1.0,
            },
        );
        self.viewers.insert(
            viewer,
            Viewer {
                subtab: Some(subtab),
            },
        );
        self.focus(viewer);
        vec![
            Effect::LoadDocument {
                document,
                revision,
                path,
            },
            Effect::RepaintViewer(viewer),
            Effect::RepaintPanel,
        ]
    }

    /// Focuses the viewer that shows the document, or shows it in `viewer`.
    /// A failed document is loaded again under a new revision.
    fn show_document(&mut self, viewer: ViewerId, id: DocumentId) -> Vec<Effect> {
        let Some(subtab) = self
            .subtabs
            .iter()
            .find(|(_, subtab)| subtab.document == id)
            .map(|(subtab, _)| *subtab)
        else {
            return Vec::new();
        };
        let shown = self
            .viewers
            .iter()
            .find(|(_, v)| v.subtab == Some(subtab))
            .map(|(viewer, _)| *viewer);
        let viewer = shown.unwrap_or(viewer);
        self.viewers.insert(
            viewer,
            Viewer {
                subtab: Some(subtab),
            },
        );
        self.focus(viewer);

        let mut effects = vec![Effect::RepaintViewer(viewer), Effect::RepaintPanel];
        if let Some(document) = self.documents.get_mut(&id)
            && matches!(document.state, DocumentState::Failed(_))
        {
            document.revision.0 += 1;
            document.state = DocumentState::Loading;
            effects.push(Effect::LoadDocument {
                document: id,
                revision: document.revision,
                path: document.path.clone(),
            });
        }
        effects
    }

    fn finish_open(
        &mut self,
        id: DocumentId,
        revision: Revision,
        state: DocumentState,
    ) -> Vec<Effect> {
        let Some(document) = self.documents.get_mut(&id) else {
            return Vec::new();
        };
        if document.revision != revision {
            return Vec::new();
        }
        document.state = state;
        let mut effects: Vec<_> = self
            .viewers
            .keys()
            .filter(|viewer| self.view(**viewer).is_some_and(|(s, _)| s.document == id))
            .map(|viewer| Effect::RepaintViewer(*viewer))
            .collect();
        effects.push(Effect::RepaintPanel);
        effects
    }

    fn move_view(
        &mut self,
        viewer: ViewerId,
        change: impl FnOnce(&Layout, Anchor) -> Anchor,
    ) -> Vec<Effect> {
        let Some((subtab, document)) = self.view(viewer) else {
            return Vec::new();
        };
        let DocumentState::Ready(layout) = &document.state else {
            return Vec::new();
        };
        if layout.pages().is_empty() {
            return Vec::new();
        }
        let anchor = change(layout, subtab.anchor);
        if anchor == subtab.anchor {
            return Vec::new();
        }
        if let Some(subtab) = self.subtab_mut(viewer) {
            subtab.anchor = anchor;
        }
        vec![Effect::RepaintViewer(viewer), Effect::RepaintPanel]
    }

    fn subtab_mut(&mut self, viewer: ViewerId) -> Option<&mut Subtab> {
        self.subtabs.get_mut(&self.viewers.get(&viewer)?.subtab?)
    }

    fn focus(&mut self, viewer: ViewerId) {
        self.recent.retain(|v| *v != viewer);
        self.recent.push(viewer);
    }

    fn new_id(&mut self) -> u64 {
        let id = self.next_id;
        self.next_id += 1;
        id
    }
}

fn page_anchor(layout: &Layout, page: u32) -> Anchor {
    Anchor::page_top(page.min(layout.pages().len() as u32 - 1))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pages() -> Vec<PageSize> {
        vec![
            PageSize {
                width: 600.0,
                height: 800.0
            };
            5
        ]
    }

    fn open(workspace: &mut Workspace, viewer: ViewerId, path: &str) -> DocumentId {
        workspace.apply(Command::Open {
            viewer,
            path: path.into(),
        });
        let document = workspace.view(viewer).unwrap().0.document;
        workspace.apply(Command::Opened {
            document,
            revision: Revision(1),
            pages: pages(),
        });
        document
    }

    fn two_viewers() -> (Workspace, ViewerId, ViewerId) {
        let mut workspace = Workspace::new();
        let first = workspace.target().unwrap();
        workspace.apply(Command::OpenViewer);
        let second = workspace.target().unwrap();
        open(&mut workspace, first, "/a.pdf");
        open(&mut workspace, second, "/b.pdf");
        (workspace, first, second)
    }

    #[test]
    fn a_command_reaches_its_captured_viewer_after_a_focus_change() {
        let (mut workspace, first, second) = two_viewers();
        let command = Command::SetZoom {
            viewer: second,
            zoom: 2.0,
        };
        workspace.apply(Command::FocusViewer(first));
        workspace.apply(command);
        assert_eq!(workspace.target(), Some(first));
        assert_eq!(workspace.view(first).unwrap().0.zoom, 1.0);
        assert_eq!(workspace.view(second).unwrap().0.zoom, 2.0);
    }

    #[test]
    fn page_navigation_stays_inside_the_document() {
        let (mut workspace, viewer, _) = two_viewers();
        assert!(workspace.apply(Command::PreviousPage(viewer)).is_empty());
        workspace.apply(Command::GoToPage { viewer, page: 99 });
        assert_eq!(workspace.view(viewer).unwrap().0.anchor.page, 4);
        workspace.apply(Command::ScrollBy {
            viewer,
            dx: 0.0,
            dy: 50.0,
        });
        assert!(workspace.apply(Command::NextPage(viewer)).is_empty());
        assert_eq!(workspace.view(viewer).unwrap().0.anchor.y, 50.0);
    }

    #[test]
    fn zoom_keeps_the_reading_position() {
        let (mut workspace, viewer, _) = two_viewers();
        workspace.apply(Command::ScrollBy {
            viewer,
            dx: 0.0,
            dy: 1000.0,
        });
        let before = workspace.view(viewer).unwrap().0.anchor;
        assert_eq!((before.page, before.y), (1, 192.0));
        workspace.apply(Command::SetZoom { viewer, zoom: 99.0 });
        let subtab = workspace.view(viewer).unwrap().0;
        assert_eq!((subtab.anchor, subtab.zoom), (before, MAX_ZOOM));
    }

    #[test]
    fn opening_the_same_file_focuses_its_viewer() {
        let (mut workspace, first, second) = two_viewers();
        assert_eq!(workspace.target(), Some(second));
        let effects = workspace.apply(Command::Open {
            viewer: second,
            path: "/a.pdf".into(),
        });
        assert!(
            !effects
                .iter()
                .any(|e| matches!(e, Effect::LoadDocument { .. }))
        );
        assert_eq!(workspace.target(), Some(first));
        assert_eq!(workspace.documents.len(), 2);
    }

    #[test]
    fn a_failed_document_can_be_retried_and_late_answers_are_ignored() {
        let mut workspace = Workspace::new();
        let viewer = workspace.target().unwrap();
        let open = Command::Open {
            viewer,
            path: "/a.pdf".into(),
        };
        workspace.apply(open.clone());
        let document = workspace.view(viewer).unwrap().0.document;
        workspace.apply(Command::OpenFailed {
            document,
            revision: Revision(1),
            error: OpenError::Unreadable("gone".into()),
        });
        workspace.apply(open);
        let late = Command::Opened {
            document,
            revision: Revision(1),
            pages: pages(),
        };
        assert!(workspace.apply(late).is_empty());
        let state = &workspace.documents[&document].state;
        assert!(matches!(state, DocumentState::Loading));
    }

    #[test]
    fn closing_the_panel_hides_it_until_no_viewer_is_left() {
        let mut workspace = Workspace::new();
        let viewer = workspace.target().unwrap();
        assert!(!workspace.apply(Command::ClosePanel).contains(&Effect::Quit));
        assert!(!workspace.panel_visible);
        workspace.apply(Command::CloseViewer(viewer));
        assert!(workspace.panel_visible);
        assert_eq!(workspace.apply(Command::ClosePanel), vec![Effect::Quit]);
    }

    #[test]
    fn closing_a_viewer_targets_the_previous_one_and_keeps_its_subtab() {
        let (mut workspace, first, second) = two_viewers();
        workspace.apply(Command::CloseViewer(second));
        assert_eq!(workspace.target(), Some(first));
        assert_eq!(workspace.subtabs.len(), 2);
    }

    #[test]
    fn an_empty_document_does_not_panic() {
        let mut workspace = Workspace::new();
        let viewer = workspace.target().unwrap();
        workspace.apply(Command::Open {
            viewer,
            path: "/empty.pdf".into(),
        });
        let document = workspace.view(viewer).unwrap().0.document;
        workspace.apply(Command::Opened {
            document,
            revision: Revision(1),
            pages: Vec::new(),
        });
        assert!(workspace.apply(Command::NextPage(viewer)).is_empty());
    }
}
