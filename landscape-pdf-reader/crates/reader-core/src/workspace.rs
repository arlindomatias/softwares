//! Documents, subtabs and viewers, and the commands that change them.
//!
//! Every viewer command names its viewer. The interface captures the target when
//! the action starts, so a later focus change cannot redirect it.

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::Arc;

use serde::{Deserialize, Serialize};

use crate::annotations::{Annotation, Annotations, Edit};
use crate::layout::{Anchor, Layout, PageMode};
use crate::protocol::{OpenError, OutlineItem};
use crate::selection::Selection;
use crate::session::{SavedDocument, SavedSubtab, SavedViewer, Session};
use crate::{Destination, DocumentId, PageSize, Revision, Rotation, SubtabId, ViewerId};

pub const MIN_ZOOM: f64 = 0.1;
pub const MAX_ZOOM: f64 = 16.0;

/// Logical pixels per point at 100% zoom.
pub const PIXELS_PER_POINT: f64 = 96.0 / 72.0;

/// Jumps kept for Back in each subtab.
const MAX_HISTORY: usize = 100;

#[derive(Clone, Debug, PartialEq)]
pub enum DocumentState {
    Loading,
    Ready,
    Failed(OpenError),
}

#[derive(Clone, Debug)]
pub struct Document {
    pub path: PathBuf,
    pub revision: Revision,
    pub state: DocumentState,
    /// Page sizes before any rotation chosen by the reader.
    pub pages: Vec<PageSize>,
    /// `None` until the worker answers.
    pub outline: Option<Vec<OutlineItem>>,
    /// Printed page labels, one per page, or empty.
    pub labels: Vec<String>,
    /// `None` until the store answers. They cannot be changed before that.
    pub annotations: Option<Annotations>,
    /// It needs a password. Text from it must not be stored.
    pub protected: bool,
}

impl Document {
    fn new(path: PathBuf) -> Self {
        Self {
            path,
            revision: Revision(1),
            state: DocumentState::Loading,
            pages: Vec::new(),
            outline: None,
            labels: Vec::new(),
            annotations: None,
            protected: false,
        }
    }

    /// The page that a typed label or number names, as a zero-based index.
    /// Printed labels win over plain numbers.
    pub fn find_page(&self, text: &str) -> Option<u32> {
        let text = text.trim();
        if text.is_empty() {
            return None;
        }
        let label = self
            .labels
            .iter()
            .position(|label| label.eq_ignore_ascii_case(text));
        let number = || {
            let number: usize = text.parse().ok()?;
            (1..=self.pages.len()).contains(&number).then(|| number - 1)
        };
        label.or_else(number).map(|page| page as u32)
    }

    /// The outline line of the chapter that contains the anchor.
    pub fn current_chapter(&self, anchor: Anchor) -> Option<usize> {
        let place = |d: Destination| (d.page, f64::from(d.top.unwrap_or(0.0)));
        let items = self.outline.as_ref()?.iter().enumerate();
        items
            .filter_map(|(index, item)| Some((index, place(item.destination?))))
            // A jump lands exactly on the heading, so allow for rounding.
            .filter(|(_, place)| *place <= (anchor.page, anchor.y + 1.0))
            .max_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal))
            .map(|(index, _)| index)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub enum Zoom {
    /// 1.0 is 100%.
    Factor(f64),
    FitPage,
    FitWidth,
}

impl Zoom {
    fn limited(self) -> Self {
        match self {
            Self::Factor(factor) => Self::Factor(factor.clamp(MIN_ZOOM, MAX_ZOOM)),
            fit => fit,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum Tool {
    #[default]
    Hand,
    SelectText,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum NightMode {
    #[default]
    Off,
    /// Dark panel, dark background and dark pages.
    On,
    /// Dark panel and background, with the original page colors.
    OriginalPages,
}

impl NightMode {
    /// Day after any night, and night after day.
    pub fn switched(self) -> Self {
        match self {
            Self::Off => Self::On,
            Self::On | Self::OriginalPages => Self::Off,
        }
    }
}

/// An independent reading position in a document.
#[derive(Clone, Debug)]
pub struct Subtab {
    pub document: DocumentId,
    /// A name chosen by the reader or taken from a link.
    pub name: Option<String>,
    /// The document position at the top left of the viewer.
    pub anchor: Anchor,
    pub zoom: Zoom,
    pub tool: Tool,
    pub selection: Option<Selection>,
    /// Holds the page mode and the rotation. Empty until the document is ready.
    pub layout: Arc<Layout>,
    back: Vec<Anchor>,
    forward: Vec<Anchor>,
    /// Larger means used later.
    used: u64,
}

impl Subtab {
    fn saved(document: DocumentId, saved: SavedSubtab) -> Self {
        let finite = |value: f64| if value.is_finite() { value } else { 0.0 };
        Self {
            document,
            name: clean_name(saved.name),
            anchor: Anchor {
                page: saved.anchor.page,
                x: finite(saved.anchor.x),
                y: finite(saved.anchor.y).max(0.0),
            },
            zoom: saved.zoom.limited(),
            tool: saved.tool,
            selection: None,
            layout: Arc::new(Layout::new(&[], saved.mode, saved.rotation)),
            back: Vec::new(),
            forward: Vec::new(),
            // The clock goes on from here and must not overflow.
            used: saved.used.min(u64::from(u32::MAX)),
        }
    }

    pub fn can_go_back(&self) -> bool {
        !self.back.is_empty()
    }

    pub fn can_go_forward(&self) -> bool {
        !self.forward.is_empty()
    }

    /// The anchor for a destination, limited to the document.
    fn place(&self, destination: Destination) -> Anchor {
        let last = self.layout.pages().len().saturating_sub(1) as u32;
        let page = destination.page.min(last);
        let height = |size: &PageSize| f64::from(size.height);
        let height = self.layout.pages().get(page as usize).map_or(0.0, height);
        // The height on the page is only known in its original orientation.
        let top = match destination.top {
            Some(top) if self.layout.rotation() == Rotation::default() => f64::from(top),
            _ => 0.0,
        };
        Anchor {
            page,
            x: self.anchor.x,
            y: if top.is_finite() {
                top.clamp(0.0, height)
            } else {
                0.0
            },
        }
    }

    /// Moves and remembers the old position for Back.
    fn jump(&mut self, anchor: Anchor) -> bool {
        if anchor == self.anchor {
            return false;
        }
        if self.back.len() == MAX_HISTORY {
            self.back.remove(0);
        }
        self.back.push(self.anchor);
        self.forward.clear();
        self.anchor = anchor;
        true
    }

    fn set_layout(&mut self, pages: &[PageSize], mode: PageMode, rotation: Rotation) {
        if rotation != self.layout.rotation() {
            // Heights do not carry over to a turned page.
            self.anchor = Anchor::page_top(self.anchor.page);
            for anchor in self.back.iter_mut().chain(&mut self.forward) {
                *anchor = Anchor::page_top(anchor.page);
            }
        }
        self.layout = Arc::new(Layout::new(pages, mode, rotation));
        if pages.is_empty() {
            // The document is loading, and its positions stay.
            return;
        }
        let last = pages.len().saturating_sub(1) as u32;
        self.anchor.page = self.anchor.page.min(last);
        self.back.retain(|anchor| anchor.page <= last);
        self.forward.retain(|anchor| anchor.page <= last);
    }
}

#[derive(Clone, Debug, Default)]
pub struct Viewer {
    pub subtab: Option<SubtabId>,
    /// Subtabs shown before, the latest last.
    previous: Vec<SubtabId>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Command {
    /// `path` must be canonical. A file that is already open shows its last-used
    /// subtab instead.
    Open {
        viewer: ViewerId,
        path: PathBuf,
    },
    /// Opens what the last run had open. Only for a workspace without documents.
    Restore(Session),
    /// The worker started again and knows no document. Each one is loaded again and
    /// keeps its positions, except `failed`.
    Reload {
        failed: Option<DocumentId>,
    },
    /// Loads a failed document again.
    Retry(DocumentId),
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
    OutlineLoaded {
        document: DocumentId,
        revision: Revision,
        items: Vec<OutlineItem>,
        labels: Vec<String>,
    },

    /// Focuses the viewer that shows the subtab, or shows it in `viewer`.
    ShowSubtab {
        viewer: ViewerId,
        subtab: SubtabId,
    },
    /// The same for the last-used subtab of a document.
    ShowDocument {
        viewer: ViewerId,
        document: DocumentId,
    },
    /// Copies `from` and shows the copy in `viewer`, at `destination` if given.
    NewSubtab {
        viewer: ViewerId,
        from: SubtabId,
        destination: Option<Destination>,
        name: Option<String>,
    },
    /// Shows the subtab in a new window. A visible subtab, or one that needs a
    /// `destination`, is copied and stays where it is.
    OpenInNewViewer {
        subtab: SubtabId,
        destination: Option<Destination>,
        name: Option<String>,
    },
    MoveToNewViewer(SubtabId),
    /// An empty name restores the default one.
    RenameSubtab {
        subtab: SubtabId,
        name: String,
    },
    /// Closing the last subtab closes the document.
    CloseSubtab(SubtabId),
    CloseDocument(DocumentId),
    /// Puts the tab of a document before another one, or at the end.
    MoveDocument {
        document: DocumentId,
        before: Option<DocumentId>,
    },

    /// Follows a link, an outline line or a search result. Back returns.
    GoTo {
        viewer: ViewerId,
        destination: Destination,
    },
    NextPage(ViewerId),
    PreviousPage(ViewerId),
    Back(ViewerId),
    Forward(ViewerId),
    /// Points, positive to the right and down. The caller keeps the view inside
    /// `Layout::band`.
    ScrollBy {
        viewer: ViewerId,
        dx: f64,
        dy: f64,
    },
    SetZoom {
        viewer: ViewerId,
        zoom: Zoom,
    },
    SetPageMode {
        viewer: ViewerId,
        mode: PageMode,
    },
    SetRotation {
        viewer: ViewerId,
        rotation: Rotation,
    },
    SetTool {
        viewer: ViewerId,
        tool: Tool,
    },
    Select {
        viewer: ViewerId,
        selection: Option<Selection>,
    },
    SetNightMode(NightMode),

    /// The store sent the annotations of a document. This clears their history.
    AnnotationsLoaded {
        document: DocumentId,
        revision: Revision,
        annotations: Vec<Annotation>,
    },
    /// One action, such as marking a selection that covers several pages.
    /// Ignored until the annotations are loaded.
    Annotate {
        document: DocumentId,
        edits: Vec<Edit>,
    },
    Undo(DocumentId),
    Redo(DocumentId),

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
    /// Ask the worker to close it and free everything kept for it.
    CloseDocument(DocumentId),
    SaveAnnotations {
        document: DocumentId,
        edits: Vec<Edit>,
    },
    RepaintViewer(ViewerId),
    RepaintPanel,
    /// Bring the window forward. Its subtab was chosen and is already visible.
    RaiseViewer(ViewerId),
    Quit,
}

#[derive(Debug)]
pub struct Workspace {
    pub documents: BTreeMap<DocumentId, Document>,
    /// Every open document, in the order of the tabs.
    tabs: Vec<DocumentId>,
    /// In the order they were created, which is also the tab order.
    pub subtabs: BTreeMap<SubtabId, Subtab>,
    pub viewers: BTreeMap<ViewerId, Viewer>,
    pub panel_visible: bool,
    pub night: NightMode,
    /// Open viewers, most recently used last. The last one is the target.
    recent: Vec<ViewerId>,
    next_id: u64,
    clock: u64,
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
            tabs: Vec::new(),
            subtabs: BTreeMap::new(),
            viewers: BTreeMap::new(),
            panel_visible: true,
            night: NightMode::Off,
            recent: Vec::new(),
            next_id: 1,
            clock: 0,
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

    pub fn viewer_of(&self, subtab: SubtabId) -> Option<ViewerId> {
        self.viewers
            .iter()
            .find(|(_, viewer)| viewer.subtab == Some(subtab))
            .map(|(id, _)| *id)
    }

    /// The open documents in the order of the tabs.
    pub fn tabs(&self) -> &[DocumentId] {
        &self.tabs
    }

    pub fn subtabs_of(&self, document: DocumentId) -> impl Iterator<Item = (SubtabId, &Subtab)> {
        self.subtabs
            .iter()
            .filter(move |(_, subtab)| subtab.document == document)
            .map(|(id, subtab)| (*id, subtab))
    }

    /// Viewers that show any subtab of the document.
    pub fn viewers_of(&self, document: DocumentId) -> Vec<ViewerId> {
        self.viewers
            .keys()
            .copied()
            .filter(|viewer| {
                self.view(*viewer)
                    .is_some_and(|(subtab, _)| subtab.document == document)
            })
            .collect()
    }

    pub fn apply(&mut self, command: Command) -> Vec<Effect> {
        match command {
            Command::Open { viewer, path } => self.open(viewer, path),
            Command::Restore(session) => self.restore(session),
            Command::Retry(document) => {
                let mut effects: Vec<_> = self.retry(document).into_iter().collect();
                let viewers = self.viewers_of(document).into_iter();
                effects.extend(viewers.map(Effect::RepaintViewer));
                effects.push(Effect::RepaintPanel);
                effects
            }
            Command::Reload { failed } => self.reload(failed),
            Command::Opened {
                document,
                revision,
                pages,
            } => self.finish_open(document, revision, Ok(pages)),
            Command::OpenFailed {
                document,
                revision,
                error,
            } => self.finish_open(document, revision, Err(error)),
            Command::OutlineLoaded {
                document,
                revision,
                items,
                labels,
            } => {
                let Some(document) = self.current(document, revision) else {
                    return Vec::new();
                };
                document.outline = Some(items);
                if labels.len() == document.pages.len() {
                    document.labels = labels;
                }
                vec![Effect::RepaintPanel]
            }
            Command::ShowSubtab { viewer, subtab } => self.show_subtab(viewer, subtab),
            Command::ShowDocument { viewer, document } => match self.last_used(document) {
                Some(subtab) => self.show_subtab(viewer, subtab),
                None => Vec::new(),
            },
            Command::NewSubtab {
                viewer,
                from,
                destination,
                name,
            } => {
                if !self.viewers.contains_key(&viewer) {
                    return Vec::new();
                }
                match self.copy_subtab(from, destination, name) {
                    Some(subtab) => self.show_subtab(viewer, subtab),
                    None => Vec::new(),
                }
            }
            Command::OpenInNewViewer {
                subtab,
                destination,
                name,
            } => {
                let copy = destination.is_some() || self.viewer_of(subtab).is_some();
                let subtab = if copy {
                    self.copy_subtab(subtab, destination, name)
                } else {
                    Some(subtab).filter(|id| self.subtabs.contains_key(id))
                };
                match subtab {
                    Some(subtab) => self.show_in_new_viewer(subtab),
                    None => Vec::new(),
                }
            }
            Command::MoveToNewViewer(subtab) => {
                if !self.subtabs.contains_key(&subtab) {
                    return Vec::new();
                }
                let origin = self.viewer_of(subtab);
                if let Some(viewer) = origin.and_then(|id| self.viewers.get_mut(&id)) {
                    viewer.subtab = None;
                }
                let mut effects = self.show_in_new_viewer(subtab);
                if let Some(origin) = origin {
                    self.restore_previous(origin);
                    effects.push(Effect::RepaintViewer(origin));
                }
                effects
            }
            Command::RenameSubtab { subtab, name } => {
                let Some(subtab) = self.subtabs.get_mut(&subtab) else {
                    return Vec::new();
                };
                subtab.name = clean_name(Some(name));
                vec![Effect::RepaintPanel]
            }
            Command::CloseSubtab(subtab) => self.close_subtabs(&[subtab]),
            Command::CloseDocument(document) => {
                let subtabs: Vec<_> = self.subtabs_of(document).map(|(id, _)| id).collect();
                self.close_subtabs(&subtabs)
            }
            Command::MoveDocument { document, before } => {
                let known = |id: &DocumentId| self.documents.contains_key(id);
                if !known(&document) || before == Some(document) || !before.iter().all(known) {
                    return Vec::new();
                }
                self.tabs.retain(|id| *id != document);
                let place = self.tabs.iter().position(|id| Some(*id) == before);
                self.tabs.insert(place.unwrap_or(self.tabs.len()), document);
                vec![Effect::RepaintPanel]
            }
            Command::GoTo {
                viewer,
                destination,
            } => self.change_ready(viewer, |subtab| subtab.jump(subtab.place(destination))),
            Command::NextPage(viewer) => self.change_ready(viewer, |subtab| {
                let next = subtab.layout.next_page(subtab.anchor.page);
                move_to_page(subtab, next)
            }),
            Command::PreviousPage(viewer) => self.change_ready(viewer, |subtab| {
                let previous = subtab.layout.previous_page(subtab.anchor.page);
                move_to_page(subtab, previous.or(Some(0)))
            }),
            Command::Back(viewer) => self.change_ready(viewer, |subtab| {
                let Some(anchor) = subtab.back.pop() else {
                    return false;
                };
                subtab.forward.push(subtab.anchor);
                subtab.anchor = anchor;
                true
            }),
            Command::Forward(viewer) => self.change_ready(viewer, |subtab| {
                let Some(anchor) = subtab.forward.pop() else {
                    return false;
                };
                subtab.back.push(subtab.anchor);
                subtab.anchor = anchor;
                true
            }),
            Command::ScrollBy { viewer, dx, dy } => self.change_ready(viewer, |subtab| {
                let offset = subtab.layout.offset(subtab.anchor) + dy;
                let anchor = subtab.layout.anchor_at(subtab.anchor.x + dx, offset);
                std::mem::replace(&mut subtab.anchor, anchor) != anchor
            }),
            Command::SetZoom { viewer, zoom } => self.change(viewer, |subtab, _| {
                let zoom = zoom.limited();
                std::mem::replace(&mut subtab.zoom, zoom) != zoom
            }),
            Command::SetPageMode { viewer, mode } => self.change(viewer, |subtab, document| {
                let rotation = subtab.layout.rotation();
                let changed = mode != subtab.layout.mode();
                subtab.set_layout(&document.pages, mode, rotation);
                changed
            }),
            Command::SetRotation { viewer, rotation } => self.change(viewer, |subtab, document| {
                let changed = rotation != subtab.layout.rotation();
                subtab.set_layout(&document.pages, subtab.layout.mode(), rotation);
                changed
            }),
            Command::SetTool { viewer, tool } => self.change(viewer, |subtab, _| {
                std::mem::replace(&mut subtab.tool, tool) != tool
            }),
            Command::Select { viewer, selection } => {
                let mut effects = self.change(viewer, |subtab, _| {
                    std::mem::replace(&mut subtab.selection, selection) != selection
                });
                effects.retain(|effect| *effect != Effect::RepaintPanel);
                effects
            }
            Command::SetNightMode(night) => {
                self.night = night;
                let mut effects = vec![Effect::RepaintPanel];
                effects.extend(self.viewers.keys().map(|id| Effect::RepaintViewer(*id)));
                effects
            }
            Command::AnnotationsLoaded {
                document: id,
                revision,
                annotations,
            } => {
                let Some(document) = self.current(id, revision) else {
                    return Vec::new();
                };
                let loaded = document.annotations.get_or_insert_default();
                loaded.reload(annotations);
                self.repaint(id)
            }
            Command::Annotate { document, edits } => self.annotate(document, |annotations| {
                let changed = annotations.edit(&edits);
                if changed { edits } else { Vec::new() }
            }),
            Command::Undo(document) => self.annotate(document, Annotations::undo),
            Command::Redo(document) => self.annotate(document, Annotations::redo),
            Command::FocusViewer(viewer) => {
                if !self.viewers.contains_key(&viewer) || self.target() == Some(viewer) {
                    return Vec::new();
                }
                self.focus(viewer);
                vec![Effect::RepaintPanel]
            }
            Command::OpenViewer => {
                let viewer = self.new_viewer();
                vec![Effect::RepaintViewer(viewer), Effect::RepaintPanel]
            }
            Command::CloseViewer(viewer) => {
                self.viewers.remove(&viewer);
                self.recent.retain(|v| *v != viewer);
                if self.viewers.is_empty() {
                    self.panel_visible = true;
                }
                self.touch_target();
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

    fn annotate(
        &mut self,
        id: DocumentId,
        change: impl FnOnce(&mut Annotations) -> Vec<Edit>,
    ) -> Vec<Effect> {
        let document = self.documents.get_mut(&id);
        let Some(annotations) = document.and_then(|d| d.annotations.as_mut()) else {
            return Vec::new();
        };
        let edits = change(annotations);
        if edits.is_empty() {
            return Vec::new();
        }
        let mut effects = self.repaint(id);
        effects.push(Effect::SaveAnnotations {
            document: id,
            edits,
        });
        effects
    }

    fn repaint(&self, document: DocumentId) -> Vec<Effect> {
        let viewers = self.viewers_of(document).into_iter();
        let mut effects: Vec<_> = viewers.map(Effect::RepaintViewer).collect();
        effects.push(Effect::RepaintPanel);
        effects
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
        if let Some(id) = existing {
            let mut effects = match self.last_used(id) {
                Some(subtab) => self.show_subtab(viewer, subtab),
                None => Vec::new(),
            };
            effects.extend(self.retry(id));
            return effects;
        }
        let document = DocumentId(self.new_id());
        let subtab = SubtabId(self.new_id());
        let revision = Revision(1);
        self.documents.insert(document, Document::new(path.clone()));
        self.tabs.push(document);
        self.subtabs.insert(
            subtab,
            Subtab {
                document,
                name: None,
                anchor: Anchor::page_top(0),
                zoom: Zoom::Factor(1.0),
                tool: Tool::default(),
                selection: None,
                layout: Arc::default(),
                back: Vec::new(),
                forward: Vec::new(),
                used: 0,
            },
        );
        let mut effects = self.show_subtab(viewer, subtab);
        effects.push(Effect::LoadDocument {
            document,
            revision,
            path,
        });
        effects
    }

    /// What `restore` needs to open the same again. The caller knows the size of
    /// each window.
    pub fn session(&self, size: impl Fn(ViewerId) -> Option<[f32; 2]>) -> Session {
        let mut places = BTreeMap::new();
        let mut documents = Vec::new();
        for id in &self.tabs {
            let document = &self.documents[id];
            // JSON holds only Unicode.
            if document.path.to_str().is_none() {
                continue;
            }
            let mut subtabs = Vec::new();
            for (subtab_id, subtab) in self.subtabs_of(*id) {
                places.insert(subtab_id, (documents.len(), subtabs.len()));
                subtabs.push(SavedSubtab {
                    // A name can be the text of a link or a chapter.
                    name: subtab.name.clone().filter(|_| !document.protected),
                    anchor: subtab.anchor,
                    zoom: subtab.zoom,
                    tool: subtab.tool,
                    mode: subtab.layout.mode(),
                    rotation: subtab.layout.rotation(),
                    used: subtab.used,
                });
            }
            documents.push(SavedDocument {
                path: document.path.clone(),
                subtabs,
            });
        }
        let viewers = self.viewers.iter().map(|(id, viewer)| SavedViewer {
            subtab: viewer.subtab.and_then(|id| places.get(&id).copied()),
            size: size(*id),
        });
        let target = self
            .viewers
            .keys()
            .position(|id| Some(*id) == self.target());
        Session {
            night: self.night,
            panel: None,
            documents,
            viewers: viewers.collect(),
            target: target.unwrap_or(0),
        }
    }

    /// The file can be damaged or edited, so nothing in it is trusted.
    fn restore(&mut self, session: Session) -> Vec<Effect> {
        if !self.documents.is_empty() {
            return Vec::new();
        }
        self.night = session.night;
        let mut places = BTreeMap::new();
        for (index, saved) in session.documents.into_iter().enumerate() {
            let open = self.documents.values().any(|d| d.path == saved.path);
            if saved.subtabs.is_empty() || open {
                continue;
            }
            let document = DocumentId(self.new_id());
            self.documents.insert(document, Document::new(saved.path));
            self.tabs.push(document);
            for (number, saved) in saved.subtabs.into_iter().enumerate() {
                let subtab = SubtabId(self.new_id());
                places.insert((index, number), subtab);
                let saved = Subtab::saved(document, saved);
                self.clock = self.clock.max(saved.used);
                self.subtabs.insert(subtab, saved);
            }
        }

        // The first window is already there.
        let mut unused = self.target();
        let mut target = unused;
        for (index, saved) in session.viewers.into_iter().enumerate() {
            let viewer = unused.take().unwrap_or_else(|| self.new_viewer());
            let subtab = saved.subtab.and_then(|place| places.get(&place).copied());
            let subtab = subtab.filter(|subtab| self.viewer_of(*subtab).is_none());
            if let Some(shown) = self.viewers.get_mut(&viewer) {
                shown.subtab = subtab;
            }
            if index == session.target {
                target = Some(viewer);
            }
        }
        if let Some(target) = target {
            self.focus(target);
            // The windows can be closed before the panel.
            if self.viewers.values().all(|viewer| viewer.subtab.is_none()) {
                self.restore_previous(target);
            }
        }

        let mut effects = self.load_all();
        effects.extend(self.viewers.keys().map(|id| Effect::RepaintViewer(*id)));
        effects.push(Effect::RepaintPanel);
        effects
    }

    /// Asks for every document that is loading. The visible ones come first.
    fn load_all(&self) -> Vec<Effect> {
        let shown = |id| self.view(id).map(|(subtab, _)| subtab.document);
        let mut order: Vec<_> = self.recent.iter().rev().filter_map(|v| shown(*v)).collect();
        order.extend(&self.tabs);
        let mut effects = Vec::new();
        for (index, id) in order.iter().enumerate() {
            let document = &self.documents[id];
            if order[..index].contains(id) || document.state != DocumentState::Loading {
                continue;
            }
            effects.push(Effect::LoadDocument {
                document: *id,
                revision: document.revision,
                path: document.path.clone(),
            });
        }
        effects
    }

    fn reload(&mut self, failed: Option<DocumentId>) -> Vec<Effect> {
        for (id, document) in &mut self.documents {
            if matches!(document.state, DocumentState::Failed(_)) {
                continue;
            }
            document.revision.0 += 1;
            document.state = if Some(*id) == failed {
                DocumentState::Failed(OpenError::Crashed)
            } else {
                DocumentState::Loading
            };
        }
        let mut effects = self.load_all();
        effects.extend(self.viewers.keys().map(|id| Effect::RepaintViewer(*id)));
        effects.push(Effect::RepaintPanel);
        effects
    }

    /// Loads a failed document again under a new revision.
    fn retry(&mut self, id: DocumentId) -> Option<Effect> {
        let document = self.documents.get_mut(&id)?;
        if !matches!(document.state, DocumentState::Failed(_)) {
            return None;
        }
        document.revision.0 += 1;
        document.state = DocumentState::Loading;
        Some(Effect::LoadDocument {
            document: id,
            revision: document.revision,
            path: document.path.clone(),
        })
    }

    fn finish_open(
        &mut self,
        id: DocumentId,
        revision: Revision,
        result: Result<Vec<PageSize>, OpenError>,
    ) -> Vec<Effect> {
        let Some(document) = self.current(id, revision) else {
            return Vec::new();
        };
        match result {
            Ok(pages) => {
                document.state = DocumentState::Ready;
                let replaced = !document.pages.is_empty() && document.pages != pages;
                if replaced {
                    document.outline = None;
                    document.labels.clear();
                }
                document.pages = pages.clone();
                for subtab in self.subtabs.values_mut().filter(|s| s.document == id) {
                    if replaced {
                        subtab.selection = None;
                    }
                    let (mode, rotation) = (subtab.layout.mode(), subtab.layout.rotation());
                    subtab.set_layout(&pages, mode, rotation);
                }
            }
            Err(error) => {
                document.protected |= error.needs_password();
                document.state = DocumentState::Failed(error);
            }
        }
        let viewers = self.viewers_of(id).into_iter();
        let mut effects: Vec<_> = viewers.map(Effect::RepaintViewer).collect();
        effects.push(Effect::RepaintPanel);
        effects
    }

    fn current(&mut self, id: DocumentId, revision: Revision) -> Option<&mut Document> {
        self.documents
            .get_mut(&id)
            .filter(|document| document.revision == revision)
    }

    fn last_used(&self, document: DocumentId) -> Option<SubtabId> {
        self.subtabs_of(document)
            .max_by_key(|(_, subtab)| subtab.used)
            .map(|(id, _)| id)
    }

    fn copy_subtab(
        &mut self,
        from: SubtabId,
        destination: Option<Destination>,
        name: Option<String>,
    ) -> Option<SubtabId> {
        let mut copy = self.subtabs.get(&from)?.clone();
        copy.selection = None;
        copy.name = clean_name(name);
        copy.back.clear();
        copy.forward.clear();
        if let Some(destination) = destination {
            copy.anchor = copy.place(destination);
        }
        let id = SubtabId(self.new_id());
        self.subtabs.insert(id, copy);
        Some(id)
    }

    fn show_subtab(&mut self, viewer: ViewerId, subtab: SubtabId) -> Vec<Effect> {
        if !self.subtabs.contains_key(&subtab) {
            return Vec::new();
        }
        let visible = self.viewer_of(subtab);
        let viewer = visible.unwrap_or(viewer);
        let Some(shown) = self.viewers.get_mut(&viewer) else {
            return Vec::new();
        };
        if let Some(displaced) = shown.subtab.replace(subtab)
            && displaced != subtab
        {
            shown.previous.retain(|id| *id != displaced);
            shown.previous.push(displaced);
        }
        self.focus(viewer);
        let mut effects = vec![Effect::RepaintViewer(viewer), Effect::RepaintPanel];
        effects.extend(visible.map(Effect::RaiseViewer));
        effects
    }

    fn show_in_new_viewer(&mut self, subtab: SubtabId) -> Vec<Effect> {
        let viewer = self.new_viewer();
        self.show_subtab(viewer, subtab)
    }

    /// Fills an empty viewer with the last subtab it showed that is still open
    /// and hidden, or else with the last-used hidden one.
    fn restore_previous(&mut self, viewer: ViewerId) {
        let hidden = |id: &SubtabId| self.subtabs.contains_key(id) && self.viewer_of(*id).is_none();
        let Some(shown) = self.viewers.get(&viewer) else {
            return;
        };
        let previous = shown.previous.iter().rev().copied().find(hidden);
        let last_used = || {
            let subtabs = self.subtabs.iter().filter(|(id, _)| hidden(id));
            subtabs.max_by_key(|(_, s)| s.used).map(|(id, _)| *id)
        };
        let subtab = previous.or_else(last_used);
        if let Some(shown) = self.viewers.get_mut(&viewer) {
            shown.previous.retain(|id| Some(*id) != subtab);
            shown.subtab = subtab;
        }
        self.touch_target();
    }

    fn close_subtabs(&mut self, closing: &[SubtabId]) -> Vec<Effect> {
        let mut emptied = Vec::new();
        for id in closing {
            let viewer = self.viewer_of(*id);
            if self.subtabs.remove(id).is_none() {
                continue;
            }
            for viewer in self.viewers.values_mut() {
                viewer.previous.retain(|previous| previous != id);
            }
            if let Some(viewer) = viewer
                && let Some(shown) = self.viewers.get_mut(&viewer)
            {
                shown.subtab = None;
                emptied.push(viewer);
            }
        }
        // The target chooses first.
        emptied.sort_by_key(|id| std::cmp::Reverse(self.recent.iter().position(|v| v == id)));
        let mut effects = vec![Effect::RepaintPanel];
        for viewer in emptied {
            self.restore_previous(viewer);
            effects.push(Effect::RepaintViewer(viewer));
        }
        let subtabs = &self.subtabs;
        self.tabs
            .retain(|id| subtabs.values().any(|s| s.document == *id));
        let closed = self
            .documents
            .extract_if(.., |id, _| !subtabs.values().any(|s| s.document == *id));
        effects.extend(closed.map(|(id, _)| Effect::CloseDocument(id)));
        effects
    }

    /// Changes the subtab shown in a viewer. `change` tells if anything changed.
    fn change(
        &mut self,
        viewer: ViewerId,
        change: impl FnOnce(&mut Subtab, &Document) -> bool,
    ) -> Vec<Effect> {
        let shown = self.viewers.get(&viewer).and_then(|v| v.subtab);
        let Some(subtab) = shown.and_then(|id| self.subtabs.get_mut(&id)) else {
            return Vec::new();
        };
        let Some(document) = self.documents.get(&subtab.document) else {
            return Vec::new();
        };
        if !change(subtab, document) {
            return Vec::new();
        }
        vec![Effect::RepaintViewer(viewer), Effect::RepaintPanel]
    }

    /// The same for changes that need the pages.
    fn change_ready(
        &mut self,
        viewer: ViewerId,
        change: impl FnOnce(&mut Subtab) -> bool,
    ) -> Vec<Effect> {
        self.change(viewer, |subtab, document| {
            let ready = document.state == DocumentState::Ready && !document.pages.is_empty();
            ready && change(subtab)
        })
    }

    fn new_viewer(&mut self) -> ViewerId {
        let viewer = ViewerId(self.new_id());
        self.viewers.insert(viewer, Viewer::default());
        self.focus(viewer);
        viewer
    }

    fn focus(&mut self, viewer: ViewerId) {
        self.recent.retain(|v| *v != viewer);
        self.recent.push(viewer);
        self.touch_target();
    }

    /// The subtab that the target shows is the last-used one.
    fn touch_target(&mut self) {
        self.clock += 1;
        let target = self.target().and_then(|id| self.viewers.get(&id));
        let shown = target.and_then(|v| v.subtab);
        if let Some(subtab) = shown.and_then(|id| self.subtabs.get_mut(&id)) {
            subtab.used = self.clock;
        }
    }

    fn new_id(&mut self) -> u64 {
        let id = self.next_id;
        self.next_id += 1;
        id
    }
}

fn move_to_page(subtab: &mut Subtab, page: Option<u32>) -> bool {
    let Some(page) = page else {
        return false;
    };
    let anchor = Anchor {
        x: subtab.anchor.x,
        ..Anchor::page_top(page)
    };
    std::mem::replace(&mut subtab.anchor, anchor) != anchor
}

fn clean_name(name: Option<String>) -> Option<String> {
    name.map(|name| name.trim().to_owned())
        .filter(|name| !name.is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::annotations::{AnnotationId, Ink, Kind};

    const PAGES: usize = 30;

    fn pages() -> Vec<PageSize> {
        let page = PageSize {
            width: 600.0,
            height: 800.0,
        };
        vec![page; PAGES]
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

    fn one_viewer() -> (Workspace, ViewerId, DocumentId) {
        let mut workspace = Workspace::new();
        let viewer = workspace.target().unwrap();
        let document = open(&mut workspace, viewer, "/a.pdf");
        (workspace, viewer, document)
    }

    fn two_viewers() -> (Workspace, ViewerId, ViewerId) {
        let (mut workspace, first, _) = one_viewer();
        workspace.apply(Command::OpenViewer);
        let second = workspace.target().unwrap();
        open(&mut workspace, second, "/b.pdf");
        (workspace, first, second)
    }

    fn shown(workspace: &Workspace, viewer: ViewerId) -> SubtabId {
        workspace.viewers[&viewer].subtab.unwrap()
    }

    fn anchor(workspace: &Workspace, viewer: ViewerId) -> Anchor {
        workspace.view(viewer).unwrap().0.anchor
    }

    fn go_to(workspace: &mut Workspace, viewer: ViewerId, page: u32, top: Option<f32>) {
        let destination = Destination { page, top };
        workspace.apply(Command::GoTo {
            viewer,
            destination,
        });
    }

    #[test]
    fn annotations_are_saved_and_repaint_every_viewer_of_the_document() {
        let (mut workspace, first, document) = one_viewer();
        let annotation = Annotation {
            id: AnnotationId(7),
            page: 3,
            kind: Kind::Point,
            ink: Ink::Yellow,
            rects: Vec::new(),
            text: String::new(),
            note: "note".into(),
            created: 1,
            modified: 1,
        };
        let edits = vec![Edit::Put(annotation)];
        let annotate = Command::Annotate {
            document,
            edits: edits.clone(),
        };
        assert!(workspace.apply(annotate.clone()).is_empty());
        let loaded = |revision| Command::AnnotationsLoaded {
            document,
            revision: Revision(revision),
            annotations: Vec::new(),
        };
        assert!(workspace.apply(loaded(9)).is_empty());
        workspace.apply(loaded(1));
        let subtab = shown(&workspace, first);
        workspace.apply(Command::OpenInNewViewer {
            subtab,
            destination: None,
            name: None,
        });
        let second = workspace.target().unwrap();
        let effects = workspace.apply(annotate);
        for viewer in [first, second] {
            assert!(effects.contains(&Effect::RepaintViewer(viewer)));
        }
        assert!(effects.contains(&Effect::SaveAnnotations { document, edits }));

        let edits = vec![Edit::Remove(AnnotationId(7))];
        let effects = workspace.apply(Command::Undo(document));
        assert!(effects.contains(&Effect::SaveAnnotations { document, edits }));
        assert!(workspace.apply(Command::Undo(document)).is_empty());
        assert_eq!(workspace.apply(Command::Redo(document)).len(), 4);
    }

    /// The primary reading workflow of the plan.
    #[test]
    fn a_figure_opens_beside_the_text_and_both_stay_independent() {
        let (mut workspace, first, _) = one_viewer();
        go_to(&mut workspace, first, 11, Some(300.0));
        let zoom = Zoom::Factor(1.25);
        workspace.apply(Command::SetZoom {
            viewer: first,
            zoom,
        });
        let reading = shown(&workspace, first);
        let before = anchor(&workspace, first);

        workspace.apply(Command::NewSubtab {
            viewer: first,
            from: reading,
            destination: Some(Destination {
                page: 27,
                top: None,
            }),
            name: Some(" Figure 4 ".into()),
        });
        let figure = shown(&workspace, first);
        assert_eq!(anchor(&workspace, first).page, 27);
        assert_eq!(workspace.subtabs[&figure].name.as_deref(), Some("Figure 4"));
        assert_eq!(workspace.subtabs[&figure].zoom, zoom);
        assert_eq!(workspace.subtabs[&reading].anchor, before);

        workspace.apply(Command::MoveToNewViewer(figure));
        let second = workspace.target().unwrap();
        assert_ne!(first, second);
        assert_eq!(shown(&workspace, first), reading);
        assert_eq!(shown(&workspace, second), figure);

        workspace.apply(Command::SetZoom {
            viewer: second,
            zoom: Zoom::Factor(3.0),
        });
        workspace.apply(Command::ScrollBy {
            viewer: second,
            dx: 0.0,
            dy: 50.0,
        });
        assert_eq!(workspace.subtabs[&reading].zoom, zoom);
        assert_eq!(anchor(&workspace, first), before);
        assert!(!workspace.subtabs[&figure].can_go_back());

        workspace.apply(Command::NewSubtab {
            viewer: first,
            from: reading,
            destination: Some(Destination {
                page: 29,
                top: None,
            }),
            name: None,
        });
        workspace.apply(Command::CloseSubtab(shown(&workspace, first)));
        assert_eq!(shown(&workspace, first), reading);
        assert_eq!(anchor(&workspace, first), before);
        assert_eq!(shown(&workspace, second), figure);
    }

    #[test]
    fn a_command_reaches_its_captured_viewer_after_a_focus_change() {
        let (mut workspace, first, second) = two_viewers();
        let command = Command::SetZoom {
            viewer: second,
            zoom: Zoom::Factor(2.0),
        };
        workspace.apply(Command::FocusViewer(first));
        workspace.apply(command);
        assert_eq!(workspace.target(), Some(first));
        assert_eq!(workspace.view(first).unwrap().0.zoom, Zoom::Factor(1.0));
        assert_eq!(workspace.view(second).unwrap().0.zoom, Zoom::Factor(2.0));
    }

    #[test]
    fn back_and_forward_follow_jumps_but_not_scrolling() {
        let (mut workspace, viewer, _) = one_viewer();
        workspace.apply(Command::ScrollBy {
            viewer,
            dx: 0.0,
            dy: 100.0,
        });
        go_to(&mut workspace, viewer, 5, None);
        go_to(&mut workspace, viewer, 9, Some(40.0));
        workspace.apply(Command::Back(viewer));
        assert_eq!(anchor(&workspace, viewer).page, 5);
        workspace.apply(Command::Back(viewer));
        assert_eq!(anchor(&workspace, viewer).y, 100.0);
        assert!(workspace.apply(Command::Back(viewer)).is_empty());
        workspace.apply(Command::Forward(viewer));
        workspace.apply(Command::Forward(viewer));
        let place = anchor(&workspace, viewer);
        assert_eq!((place.page, place.y), (9, 40.0));
        workspace.apply(Command::Back(viewer));
        go_to(&mut workspace, viewer, 2, None);
        assert!(workspace.apply(Command::Forward(viewer)).is_empty());
    }

    #[test]
    fn page_navigation_stays_inside_the_document() {
        let (mut workspace, viewer, _) = one_viewer();
        assert!(workspace.apply(Command::PreviousPage(viewer)).is_empty());
        go_to(&mut workspace, viewer, 999, Some(f32::NAN));
        let last = anchor(&workspace, viewer);
        assert_eq!((last.page, last.y), (PAGES as u32 - 1, 0.0));
        workspace.apply(Command::ScrollBy {
            viewer,
            dx: 0.0,
            dy: 50.0,
        });
        assert!(workspace.apply(Command::NextPage(viewer)).is_empty());
        assert_eq!(anchor(&workspace, viewer).y, 50.0);
        go_to(&mut workspace, viewer, 0, Some(70.0));
        workspace.apply(Command::PreviousPage(viewer));
        assert_eq!(anchor(&workspace, viewer).y, 0.0);
    }

    #[test]
    fn mode_and_rotation_belong_to_the_subtab_and_keep_the_page() {
        let (mut workspace, viewer, _) = one_viewer();
        let first = shown(&workspace, viewer);
        workspace.apply(Command::NewSubtab {
            viewer,
            from: first,
            destination: None,
            name: None,
        });
        go_to(&mut workspace, viewer, 7, Some(200.0));
        workspace.apply(Command::SetPageMode {
            viewer,
            mode: PageMode::Facing,
        });
        assert_eq!(anchor(&workspace, viewer).y, 200.0);
        workspace.apply(Command::NextPage(viewer));
        assert_eq!(anchor(&workspace, viewer).page, 8);
        workspace.apply(Command::SetRotation {
            viewer,
            rotation: Rotation::new(1),
        });
        let subtab = workspace.view(viewer).unwrap().0;
        assert_eq!(subtab.layout.pages()[0].width, 800.0);
        assert_eq!((subtab.anchor.page, subtab.anchor.y), (8, 0.0));
        assert_eq!(subtab.layout.mode(), PageMode::Facing);
        let other = &workspace.subtabs[&first].layout;
        assert_eq!(other.mode(), PageMode::Continuous);
        assert_eq!(other.rotation(), Rotation::default());
    }

    #[test]
    fn zoom_keeps_the_reading_position_and_its_limits() {
        let (mut workspace, viewer, _) = one_viewer();
        go_to(&mut workspace, viewer, 1, Some(192.0));
        let before = anchor(&workspace, viewer);
        workspace.apply(Command::SetZoom {
            viewer,
            zoom: Zoom::Factor(99.0),
        });
        let subtab = workspace.view(viewer).unwrap().0;
        assert_eq!(
            (subtab.anchor, subtab.zoom),
            (before, Zoom::Factor(MAX_ZOOM))
        );
    }

    #[test]
    fn opening_the_same_file_shows_its_last_used_subtab() {
        let (mut workspace, first, second) = two_viewers();
        let original = shown(&workspace, first);
        workspace.apply(Command::NewSubtab {
            viewer: first,
            from: original,
            destination: None,
            name: None,
        });
        let copy = shown(&workspace, first);
        workspace.apply(Command::FocusViewer(second));
        let open = Command::Open {
            viewer: second,
            path: "/a.pdf".into(),
        };
        let effects = workspace.apply(open);
        let loads = |e: &Effect| matches!(e, Effect::LoadDocument { .. });
        assert!(!effects.iter().any(loads));
        assert_eq!(workspace.target(), Some(first));
        assert_eq!(shown(&workspace, first), copy);
        assert_eq!(workspace.documents.len(), 2);
    }

    #[test]
    fn a_document_tab_shows_the_subtab_being_read() {
        let (mut workspace, first, document) = one_viewer();
        let reading = shown(&workspace, first);
        workspace.apply(Command::NewSubtab {
            viewer: first,
            from: reading,
            destination: None,
            name: None,
        });
        let figure = shown(&workspace, first);
        workspace.apply(Command::MoveToNewViewer(figure));
        let second = workspace.target().unwrap();
        let show = Command::ShowDocument {
            viewer: second,
            document,
        };
        let effects = workspace.apply(show.clone());
        assert_eq!(workspace.target(), Some(second));
        assert!(effects.contains(&Effect::RaiseViewer(second)));
        workspace.apply(Command::CloseViewer(second));
        workspace.apply(Command::ShowDocument {
            viewer: first,
            document,
        });
        assert_eq!(shown(&workspace, first), reading);

        let effects = workspace.apply(Command::ShowSubtab {
            viewer: first,
            subtab: figure,
        });
        assert!(!effects.contains(&Effect::RaiseViewer(first)));
        workspace.apply(Command::CloseSubtab(figure));
        assert_eq!(shown(&workspace, first), reading);
    }

    #[test]
    fn closing_a_document_lets_the_target_choose_first() {
        let (mut workspace, first, hidden) = one_viewer();
        let closing = open(&mut workspace, first, "/b.pdf");
        workspace.apply(Command::OpenInNewViewer {
            subtab: shown(&workspace, first),
            destination: None,
            name: None,
        });
        workspace.apply(Command::FocusViewer(first));
        workspace.apply(Command::CloseDocument(closing));
        assert_eq!(workspace.view(first).unwrap().0.document, hidden);
        let other = workspace.viewers.keys().find(|v| **v != first).unwrap();
        assert!(workspace.view(*other).is_none());
    }

    #[test]
    fn history_is_limited_and_survives_forward_and_rotation() {
        let (mut workspace, viewer, _) = one_viewer();
        for jump in 0..150 {
            go_to(&mut workspace, viewer, jump % 2 + 1, Some(10.0));
        }
        let steps = |workspace: &mut Workspace| {
            (0..200)
                .take_while(|_| !workspace.apply(Command::Back(viewer)).is_empty())
                .count()
        };
        assert_eq!(steps(&mut workspace), MAX_HISTORY);
        workspace.apply(Command::Forward(viewer));
        workspace.apply(Command::Forward(viewer));
        workspace.apply(Command::SetRotation {
            viewer,
            rotation: Rotation::new(1),
        });
        workspace.apply(Command::Back(viewer));
        assert_eq!(anchor(&workspace, viewer).y, 0.0);
        assert_eq!(steps(&mut workspace), 1);
    }

    #[test]
    fn empty_and_miscounted_labels_never_name_a_page() {
        let (mut workspace, _, document) = one_viewer();
        let revision = Revision(1);
        let load = |workspace: &mut Workspace, labels: Vec<String>| {
            workspace.apply(Command::OutlineLoaded {
                document,
                revision,
                items: Vec::new(),
                labels,
            });
        };
        load(&mut workspace, vec!["x".into(); PAGES - 1]);
        assert_eq!(workspace.documents[&document].find_page("x"), None);
        load(&mut workspace, vec![String::new(); PAGES]);
        assert_eq!(workspace.documents[&document].find_page(" "), None);
        assert_eq!(workspace.documents[&document].find_page("3"), Some(2));
    }

    #[test]
    fn a_visible_subtab_is_never_shown_twice() {
        let (mut workspace, first, second) = two_viewers();
        let subtab = shown(&workspace, first);
        workspace.apply(Command::ShowSubtab {
            viewer: second,
            subtab,
        });
        assert_eq!(workspace.target(), Some(first));
        workspace.apply(Command::OpenInNewViewer {
            subtab,
            destination: None,
            name: None,
        });
        let third = workspace.target().unwrap();
        assert_ne!(shown(&workspace, third), subtab);
        assert_eq!(shown(&workspace, first), subtab);
        let visible: Vec<_> = workspace
            .viewers
            .values()
            .filter_map(|v| v.subtab)
            .collect();
        let mut unique = visible.clone();
        unique.sort();
        unique.dedup();
        assert_eq!(visible.len(), unique.len());
    }

    #[test]
    fn a_hidden_subtab_opens_in_a_new_viewer_without_a_copy() {
        let (mut workspace, first, _) = one_viewer();
        let hidden = shown(&workspace, first);
        open(&mut workspace, first, "/b.pdf");
        workspace.apply(Command::OpenInNewViewer {
            subtab: hidden,
            destination: None,
            name: None,
        });
        let second = workspace.target().unwrap();
        assert_eq!(shown(&workspace, second), hidden);
        assert_eq!(workspace.subtabs.len(), 2);
    }

    #[test]
    fn closing_a_document_closes_its_views_and_shows_other_subtabs() {
        let (mut workspace, first, second) = two_viewers();
        let a = workspace.view(first).unwrap().0.document;
        workspace.apply(Command::ShowDocument {
            viewer: second,
            document: a,
        });
        workspace.apply(Command::OpenInNewViewer {
            subtab: shown(&workspace, first),
            destination: None,
            name: None,
        });
        assert_eq!(workspace.viewers_of(a).len(), 2);
        let effects = workspace.apply(Command::CloseDocument(a));
        assert!(effects.contains(&Effect::CloseDocument(a)));
        assert!(workspace.viewers_of(a).is_empty());
        assert_eq!(workspace.documents.len(), 1);
        assert_eq!(workspace.viewers.len(), 3);
        assert!(workspace.view(second).is_some());
        assert!(workspace.viewers[&first].subtab.is_none());
    }

    #[test]
    fn closing_the_last_subtab_closes_the_document() {
        let (mut workspace, viewer, document) = one_viewer();
        let effects = workspace.apply(Command::CloseSubtab(shown(&workspace, viewer)));
        assert!(effects.contains(&Effect::CloseDocument(document)));
        assert!(workspace.view(viewer).is_none());
        let late = Command::OutlineLoaded {
            document,
            revision: Revision(1),
            items: Vec::new(),
            labels: Vec::new(),
        };
        assert!(workspace.apply(late).is_empty());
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
        let retried = workspace.apply(open);
        assert!(retried.contains(&Effect::LoadDocument {
            document,
            revision: Revision(2),
            path: "/a.pdf".into(),
        }));
        let late = Command::Opened {
            document,
            revision: Revision(1),
            pages: pages(),
        };
        assert!(workspace.apply(late).is_empty());
        assert_eq!(workspace.documents[&document].state, DocumentState::Loading);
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
        go_to(&mut workspace, viewer, 3, None);
        workspace.apply(Command::SetRotation {
            viewer,
            rotation: Rotation::new(3),
        });
    }

    #[test]
    fn pages_are_found_by_label_and_chapters_by_position() {
        let (mut workspace, viewer, document) = one_viewer();
        let line = |title: &str, depth, page, top| OutlineItem {
            title: title.into(),
            depth,
            destination: Some(Destination { page, top }),
        };
        let mut labels: Vec<_> = (1..=PAGES).map(|n| n.to_string()).collect();
        labels[0] = "i".into();
        labels[1] = "1".into();
        workspace.apply(Command::OutlineLoaded {
            document,
            revision: Revision(1),
            items: vec![
                line("Introduction", 0, 1, None),
                line("Methods", 0, 4, Some(100.0)),
                line("Samples", 1, 4, Some(500.0)),
            ],
            labels,
        });
        let document = workspace.view(viewer).unwrap().1;
        assert_eq!(document.find_page("I"), Some(0));
        assert_eq!(document.find_page("1"), Some(1));
        assert_eq!(document.find_page("12"), Some(11));
        assert_eq!(document.find_page("0"), None);
        assert_eq!(document.find_page("99"), None);
        let chapter = |page, y| document.current_chapter(Anchor { page, x: 0.0, y });
        assert_eq!(chapter(0, 0.0), None);
        assert_eq!(chapter(3, 0.0), Some(0));
        assert_eq!(chapter(4, 100.0), Some(1));
        assert_eq!(chapter(9, 0.0), Some(2));
    }

    fn reopen(workspace: &Workspace) -> (Workspace, Vec<Effect>) {
        let mut next = Workspace::new();
        let effects = next.apply(Command::Restore(workspace.session(|_| None)));
        let documents: Vec<_> = next.documents.keys().copied().collect();
        for document in documents {
            next.apply(Command::Opened {
                document,
                revision: Revision(1),
                pages: pages(),
            });
        }
        (next, effects)
    }

    #[test]
    fn a_moved_tab_keeps_its_place_in_the_session() {
        let (mut workspace, viewer, a) = one_viewer();
        let b = open(&mut workspace, viewer, "/b.pdf");
        let c = open(&mut workspace, viewer, "/c.pdf");
        assert_eq!(workspace.tabs(), [a, b, c]);
        let mut place = |document, before| {
            workspace.apply(Command::MoveDocument { document, before });
            workspace.tabs().to_vec()
        };
        assert_eq!(place(c, Some(a)), [c, a, b]);
        assert_eq!(place(c, Some(b)), [a, c, b]);
        assert_eq!(place(a, None), [c, b, a]);
        // Nothing changes for the tab itself or for closed documents.
        assert_eq!(place(b, Some(b)), [c, b, a]);
        assert_eq!(place(b, Some(DocumentId(99))), [c, b, a]);
        assert_eq!(place(DocumentId(99), None), [c, b, a]);

        let (next, _) = reopen(&workspace);
        let paths = next.tabs().iter().map(|id| next.documents[id].path.clone());
        assert_eq!(
            paths.collect::<Vec<_>>(),
            ["/c.pdf", "/b.pdf", "/a.pdf"].map(PathBuf::from)
        );
        assert_eq!(
            next.view(next.target().unwrap()).unwrap().1.path,
            PathBuf::from("/c.pdf")
        );

        workspace.apply(Command::CloseDocument(b));
        assert_eq!(workspace.tabs(), [c, a]);
        let d = open(&mut workspace, viewer, "/d.pdf");
        assert_eq!(workspace.tabs(), [c, a, d]);
    }

    #[test]
    fn a_session_restores_every_position_and_window() {
        let (mut workspace, first, a) = one_viewer();
        workspace.apply(Command::SetPageMode {
            viewer: first,
            mode: PageMode::Facing,
        });
        workspace.apply(Command::SetRotation {
            viewer: first,
            rotation: Rotation::new(1),
        });
        workspace.apply(Command::SetZoom {
            viewer: first,
            zoom: Zoom::FitWidth,
        });
        workspace.apply(Command::OpenViewer);
        let second = workspace.target().unwrap();
        let b = open(&mut workspace, second, "/b.pdf");
        workspace.apply(Command::GoTo {
            viewer: second,
            destination: Destination {
                page: 11,
                top: Some(120.0),
            },
        });
        workspace.apply(Command::SetNightMode(NightMode::On));

        let (next, effects) = reopen(&workspace);
        let viewers: Vec<_> = next.viewers.keys().copied().collect();
        assert_eq!(next.target(), Some(viewers[1]));
        assert_eq!(next.night, NightMode::On);
        for (old, new) in [(first, viewers[0]), (second, viewers[1])] {
            let ((old, old_document), (new, new_document)) =
                (workspace.view(old).unwrap(), next.view(new).unwrap());
            assert_eq!(old_document.path, new_document.path);
            assert_eq!((old.anchor, old.zoom), (new.anchor, new.zoom));
            assert_eq!(old.layout.mode(), new.layout.mode());
            assert_eq!(old.layout.rotation(), new.layout.rotation());
        }
        // The target loads first.
        let first_path = effects.iter().find_map(|effect| match effect {
            Effect::LoadDocument { path, .. } => Some(path.clone()),
            _ => None,
        });
        assert_eq!(first_path.as_ref(), Some(&workspace.documents[&b].path));
        assert_ne!(first_path.as_ref(), Some(&workspace.documents[&a].path));
    }

    #[test]
    fn a_session_without_windows_shows_the_last_used_subtab() {
        let (mut workspace, viewer, _) = one_viewer();
        open(&mut workspace, viewer, "/b.pdf");
        workspace.apply(Command::CloseViewer(viewer));
        let (next, _) = reopen(&workspace);
        let (_, document) = next.view(next.target().unwrap()).unwrap();
        assert_eq!(document.path, PathBuf::from("/b.pdf"));
    }

    #[test]
    fn a_damaged_session_leaves_a_valid_workspace() {
        let (mut workspace, viewer, document) = one_viewer();
        workspace.apply(Command::NextPage(viewer));
        let mut session = workspace.session(|_| None);
        session.documents.push(session.documents[0].clone());
        let saved = &mut session.documents[0].subtabs[0];
        saved.anchor.page = 9999;
        saved.zoom = Zoom::Factor(1e9);
        let shown = session.viewers[0].clone();
        session.viewers.push(shown);
        session.viewers.push(SavedViewer {
            subtab: Some((7, 7)),
            size: None,
        });
        session.target = 50;
        let mut next = Workspace::new();
        next.apply(Command::Restore(session));
        assert_eq!((next.documents.len(), next.viewers.len()), (1, 3));
        let id = *next.documents.keys().next().unwrap();
        next.apply(Command::Opened {
            document: id,
            revision: Revision(1),
            pages: pages(),
        });
        let (subtab, _) = next.view(next.target().unwrap()).unwrap();
        assert_eq!(subtab.anchor.page, PAGES as u32 - 1);
        assert_eq!(subtab.zoom, Zoom::Factor(MAX_ZOOM));
        assert_eq!(next.viewers_of(id).len(), 1);
        assert!(workspace.documents.contains_key(&document));
    }

    #[test]
    fn a_reload_keeps_positions_and_closes_only_the_failed_document() {
        let (mut workspace, viewer, a) = one_viewer();
        workspace.apply(Command::GoTo {
            viewer,
            destination: Destination {
                page: 5,
                top: Some(40.0),
            },
        });
        let before = workspace.view(viewer).unwrap().0.anchor;
        workspace.apply(Command::OpenViewer);
        let second = workspace.target().unwrap();
        let b = open(&mut workspace, second, "/b.pdf");
        let effects = workspace.apply(Command::Reload { failed: Some(b) });
        let loaded: Vec<_> = (effects.iter())
            .filter_map(|effect| match effect {
                Effect::LoadDocument {
                    document, revision, ..
                } => Some((*document, *revision)),
                _ => None,
            })
            .collect();
        assert_eq!(loaded, [(a, Revision(2))]);
        // An answer from before the reload.
        workspace.apply(Command::Opened {
            document: a,
            revision: Revision(1),
            pages: Vec::new(),
        });
        assert_eq!(workspace.documents[&a].state, DocumentState::Loading);
        workspace.apply(Command::Opened {
            document: a,
            revision: Revision(2),
            pages: pages(),
        });
        let subtab = workspace.view(viewer).unwrap().0;
        assert_eq!(subtab.anchor, before);
        assert!(subtab.can_go_back());
        let failed = DocumentState::Failed(OpenError::Crashed);
        assert_eq!(workspace.documents[&b].state, failed);

        // Opening it again is a new attempt.
        let effects = workspace.apply(Command::Open {
            viewer: second,
            path: "/b.pdf".into(),
        });
        let load =
            |e: &Effect| matches!(e, Effect::LoadDocument { document, .. } if *document == b);
        assert!(effects.iter().any(load));
    }

    #[test]
    fn a_protected_document_keeps_its_place_and_stores_no_names() {
        let (mut workspace, viewer, document) = one_viewer();
        workspace.apply(Command::GoTo {
            viewer,
            destination: Destination { page: 5, top: None },
        });
        let subtab = shown(&workspace, viewer);
        workspace.apply(Command::RenameSubtab {
            subtab,
            name: "Chapter".into(),
        });
        let name = |w: &Workspace| w.session(|_| None).documents[0].subtabs[0].name.clone();
        assert_eq!(name(&workspace), Some("Chapter".into()));

        workspace.apply(Command::Reload { failed: None });
        workspace.apply(Command::OpenFailed {
            document,
            revision: Revision(2),
            error: OpenError::PasswordRequired,
        });
        let effects = workspace.apply(Command::Retry(document));
        assert!(matches!(&effects[0], Effect::LoadDocument { revision, .. } if revision.0 == 3));
        workspace.apply(Command::Opened {
            document,
            revision: Revision(3),
            pages: pages(),
        });
        assert_eq!(workspace.view(viewer).unwrap().0.anchor.page, 5);
        assert_eq!(name(&workspace), None);
    }
}
