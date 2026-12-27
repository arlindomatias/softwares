//! State shared by all windows, and the only place that applies commands.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::mpsc::{Receiver, Sender};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::thread;
use std::time::{Duration, Instant};

use eframe::egui::{
    ColorImage, Context, Event, Key, Pos2, Theme, UserAttentionType, Vec2, ViewportCommand,
    ViewportId, vec2,
};
use reader_core::annotations::{AnnotationId, FromStore, ToStore};
use reader_core::layout::Anchor;
use reader_core::protocol::{FromWorker, Glyph, Link, Password, Properties, TileKey, ToWorker};
use reader_core::selection::{self, Caret};
use reader_core::services::{FromServices, ToServices};
use reader_core::session::Session;
use reader_core::workspace::{
    Command, Document, DocumentState, Effect, NightMode, Tool, Workspace,
};
use reader_core::{Colors, Destination, DocumentId, PageRect, Revision, SubtabId, ViewerId};
use reader_services::UnboundedSender;
use reader_store::SessionFile;

use crate::backend::Restart;
use crate::bench::Probe;
use crate::chat::Chat;
use crate::input::Flick;
use crate::notes::{Draft, Excerpt, Leaving, Notes, PATIENCE, Saving};
use crate::search::{self, Search, Status};
use crate::settings::Settings;
use crate::tiles::{Place, Tiles};
use crate::translation::Translator;
use crate::view::View;
use crate::web;

pub const WORKER_LOST: &str = "The PDF worker stopped. Restart the reader.";
/// The panel follows scrolling at this interval, so it does not slow the page.
const PANEL_DELAY: Duration = Duration::from_millis(100);
/// Points kept above a match.
const MATCH_MARGIN: f32 = 72.0;
/// A document that stops the worker twice in this time is not loaded again.
const CRASH_LOOP: Duration = Duration::from_secs(60);
/// The longest time that a new position exists only in memory.
const SESSION_INTERVAL: Duration = Duration::from_secs(2);
/// Limits for the saved size of a window.
const WINDOW_SIZES: (f32, f32) = (320.0, 10_000.0);
/// Pages whose text stays in memory when they are neither shown nor selected.
const MAX_TEXTS: usize = 200;

/// The size of a viewer window and its wheel state.
#[derive(Clone, Copy)]
pub struct Screen {
    /// Logical pixels.
    pub size: Vec2,
    /// The size outside full screen, for the next start.
    pub window_size: Vec2,
    pub pixels_per_point: f32,
    pub flick: Flick,
}

impl Default for Screen {
    fn default() -> Self {
        Self {
            size: vec2(900.0, 900.0),
            window_size: vec2(900.0, 900.0),
            pixels_per_point: 1.0,
            flick: Flick::default(),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Side {
    Panel,
    Viewer,
}

/// A text field of the panel that a shortcut focuses.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Field {
    Find,
    /// The note of the chosen annotation.
    Note,
    /// The question for the chat.
    Question,
    /// The password of the target's document.
    Password,
}

/// Where typed keys go. Wayland cannot move the focus between windows, and an X11
/// window manager may refuse to. The focused window then passes its keys on.
pub struct Keyboard {
    /// The side whose window has the focus.
    pub typed_in: Side,
    pub passing: bool,
    /// Keys on their way to a side.
    pub passed: Vec<(Side, Event)>,
    /// Keys whose press was passed on and that are still down.
    pub held: HashSet<Key>,
    /// Events of an unfinished pass that were already sorted.
    pub sorted: HashMap<ViewportId, usize>,
}

/// The size for a restored window. The file that held it can be damaged.
pub fn window_size(size: [f32; 2]) -> Option<Vec2> {
    let (least, most) = WINDOW_SIZES;
    let limit = |side: f32| side.is_finite().then(|| side.clamp(least, most));
    Some(vec2(limit(size[0])?, limit(size[1])?))
}

pub struct State {
    pub workspace: Workspace,
    pub settings: Settings,
    pub settings_writer: Option<Sender<String>>,
    pub tiles: Tiles,
    /// Badge numbers. An open viewer keeps its number when another one closes.
    pub badges: BTreeMap<ViewerId, usize>,
    pub screens: BTreeMap<ViewerId, Screen>,
    /// The sizes that restored viewers had. Their windows open with them.
    pub first_sizes: BTreeMap<ViewerId, Vec2>,
    pub panel_size: Option<Vec2>,
    /// Brings the panel forward on Wayland with the token of another program.
    pub raise_panel: Option<Box<dyn Fn(String) + Send>>,
    /// `None` until the worker answers.
    pub links: HashMap<(DocumentId, Revision, u32), Option<Vec<Link>>>,
    /// The document asked about last. `None` until the worker answers.
    pub properties: Option<(DocumentId, Revision, Option<Properties>)>,
    /// `None` until the worker answers.
    pub texts: HashMap<(DocumentId, Revision, u32), Option<Vec<Glyph>>>,
    pub searches: BTreeMap<DocumentId, Search>,
    pub notes: BTreeMap<DocumentId, Notes>,
    /// The annotation that the panel shows.
    pub chosen: Option<(DocumentId, AnnotationId)>,
    pub chosen_subtab: Option<SubtabId>,
    pub draft: Option<Draft>,
    pub excerpt: Option<Excerpt>,
    /// The viewer where a selection is being dragged.
    pub selecting: Option<ViewerId>,
    pub saving: Saving,
    pub translator: Translator,
    pub chat: Chat,
    pub leaving: Option<Leaving>,
    /// A file dialog must open. It holds the viewer that asked for it.
    pub choose_file: Option<Option<ViewerId>>,
    /// The file dialog is open.
    pub choosing_file: bool,
    pub keyboard: Keyboard,
    /// Windows whose menu must close, because another window was clicked.
    pub left_menus: HashSet<ViewportId>,
    pub focus_field: Option<Field>,
    /// The keyboard just moved to the panel. A field that kept its focus then
    /// belongs to the current target.
    pub panel_entered: bool,
    pub probe: Option<Probe>,
    pub error: Option<String>,
    pub quitting: bool,
    /// Nothing can be opened or drawn any more.
    pub worker_lost: bool,
    /// For a new worker. They are never stored.
    passwords: HashMap<DocumentId, Password>,
    /// The document that the worker reads.
    working: Option<DocumentId>,
    /// The last time that each document stopped the worker.
    crashes: HashMap<Option<DocumentId>, Instant>,
    /// The subtab each document was opened with.
    first_subtabs: HashMap<DocumentId, SubtabId>,
    outlines_requested: HashSet<(DocumentId, Revision)>,
    viewer_closed: Option<Instant>,
    worker: Sender<ToWorker>,
}

impl State {
    pub fn new(
        worker: Sender<ToWorker>,
        store: Sender<ToStore>,
        services: UnboundedSender<ToServices>,
    ) -> Self {
        let mut state = Self {
            workspace: Workspace::new(),
            settings: Settings::default(),
            settings_writer: None,
            tiles: Tiles::default(),
            badges: BTreeMap::new(),
            screens: BTreeMap::new(),
            first_sizes: BTreeMap::new(),
            panel_size: None,
            raise_panel: None,
            links: HashMap::new(),
            properties: None,
            texts: HashMap::new(),
            searches: BTreeMap::new(),
            notes: BTreeMap::new(),
            chosen: None,
            chosen_subtab: None,
            draft: None,
            excerpt: None,
            selecting: None,
            saving: Saving::new(store),
            chat: Chat::new(services.clone()),
            translator: Translator::new(services),
            leaving: None,
            choose_file: None,
            choosing_file: false,
            keyboard: Keyboard {
                typed_in: Side::Panel,
                passing: false,
                passed: Vec::new(),
                held: HashSet::new(),
                sorted: HashMap::new(),
            },
            left_menus: HashSet::new(),
            focus_field: None,
            panel_entered: false,
            probe: None,
            error: None,
            quitting: false,
            worker_lost: false,
            passwords: HashMap::new(),
            working: None,
            crashes: HashMap::new(),
            first_subtabs: HashMap::new(),
            outlines_requested: HashSet::new(),
            viewer_closed: None,
            worker,
        };
        state.sync_viewers();
        state
    }

    /// Applies a command and sends its messages to the worker and the store. The
    /// note being written goes on. Returns the window work.
    pub fn apply_now(&mut self, command: Command) -> Vec<Effect> {
        if let Command::Annotate { document, .. }
        | Command::Undo(document)
        | Command::Redo(document) = &command
            && self.can_annotate(*document).is_err()
        {
            return Vec::new();
        }
        if matches!(command, Command::Open { .. }) {
            if self.worker_lost {
                self.error = Some(WORKER_LOST.into());
                return vec![Effect::RepaintPanel];
            }
            self.error = None;
        }
        let mut effects = self.workspace.apply(command);
        for effect in &effects {
            match effect {
                Effect::LoadDocument {
                    document,
                    revision,
                    path,
                } => {
                    let first = self.workspace.subtabs_of(*document).next();
                    if let Some((subtab, _)) = first {
                        self.first_subtabs.entry(*document).or_insert(subtab);
                    }
                    self.send([ToWorker::Open {
                        document: *document,
                        revision: *revision,
                        path: path.clone(),
                        password: self.passwords.get(document).cloned(),
                    }]);
                }
                Effect::CloseDocument(document) => self.free(*document),
                _ => {}
            }
        }
        self.sync_viewers();
        self.note_effects(&mut effects);
        effects
    }

    fn free(&mut self, document: DocumentId) {
        self.stop_search(document);
        self.searches.remove(&document);
        self.close_notes(document);
        self.chat.close(document);
        self.links.retain(|(id, ..), _| *id != document);
        self.texts.retain(|(id, ..), _| *id != document);
        self.first_subtabs.remove(&document);
        self.passwords.remove(&document);
        self.outlines_requested.retain(|(id, _)| *id != document);
        let messages = self.tiles.close_document(document);
        self.send(messages);
        self.send([ToWorker::Close { document }]);
    }

    /// A lost worker is reported by `Shared::listen`, so send errors are ignored.
    pub fn send(&self, messages: impl IntoIterator<Item = ToWorker>) {
        for message in messages {
            let _ = self.worker.send(message);
        }
    }

    fn sync_viewers(&mut self) {
        let open = &self.workspace.viewers;
        let closed: Vec<_> = self
            .badges
            .extract_if(.., |viewer, _| !open.contains_key(viewer))
            .collect();
        if !closed.is_empty() {
            self.viewer_closed = Some(Instant::now());
        }
        for (viewer, _) in closed {
            self.selecting.take_if(|selecting| *selecting == viewer);
            self.screens.remove(&viewer);
            let messages = self.tiles.close_viewer(viewer);
            self.send(messages);
        }
        for viewer in self.workspace.viewers.keys() {
            if !self.badges.contains_key(viewer) {
                let free = (1..).find(|n| !self.badges.values().any(|badge| badge == n));
                self.badges.insert(*viewer, free.unwrap_or_default());
            }
        }
    }

    /// The compositor hands the focus of a closed viewer to another window.
    pub fn viewer_just_closed(&self) -> bool {
        self.viewer_closed
            .is_some_and(|closed| closed.elapsed() < Duration::from_secs(1))
    }

    pub fn screen(&self, viewer: ViewerId) -> Screen {
        self.screens.get(&viewer).copied().unwrap_or_default()
    }

    /// What a viewer shows, once its document has pages.
    pub fn view(&self, viewer: ViewerId) -> Option<View<'_>> {
        let (subtab, document) = self.workspace.view(viewer)?;
        if document.state != DocumentState::Ready || document.pages.is_empty() {
            return None;
        }
        let screen = self.screen(viewer);
        Some(View::new(
            &subtab.layout,
            subtab.anchor,
            subtab.zoom,
            screen.size,
            screen.pixels_per_point,
        ))
    }

    pub fn colors(&self) -> Colors {
        match self.workspace.night {
            NightMode::On => Colors::Night,
            NightMode::Off | NightMode::OriginalPages => Colors::Original,
        }
    }

    pub fn subtab_name(&self, id: SubtabId) -> String {
        let Some(subtab) = self.workspace.subtabs.get(&id) else {
            return String::new();
        };
        if let Some(name) = &subtab.name {
            return name.clone();
        }
        if self.first_subtabs.get(&subtab.document) == Some(&id) {
            return "Reading".into();
        }
        let document = self.workspace.documents.get(&subtab.document);
        let label = document.map(|document| page_label(document, subtab.anchor.page));
        format!("Page {}", label.unwrap_or_default())
    }

    /// The link under a position in a viewer.
    pub fn link_at(&self, viewer: ViewerId, position: Pos2) -> Option<&Link> {
        let (subtab, document) = self.workspace.view(viewer)?;
        let (page, point) = self.view(viewer)?.page_at(position)?;
        let size = *document.pages.get(page as usize)?;
        let links = self
            .links
            .get(&(subtab.document, document.revision, page))?;
        links.as_ref()?.iter().find(|link| {
            let rect = subtab.layout.rotation().rect(link.rect, size);
            let (x, y) = (rect.left..=rect.right, rect.top..=rect.bottom);
            x.contains(&point.x) && y.contains(&point.y)
        })
    }

    /// Asks for the links of the visible pages, once for each page.
    pub fn request_links(&mut self, viewer: ViewerId) {
        let (Some((subtab, shown)), Some(view)) = (self.workspace.view(viewer), self.view(viewer))
        else {
            return;
        };
        let (document, revision) = (subtab.document, shown.revision);
        for page in view.visible_pages() {
            if let std::collections::hash_map::Entry::Vacant(entry) =
                self.links.entry((document, revision, page))
            {
                entry.insert(None);
                self.send([ToWorker::Links {
                    document,
                    revision,
                    page,
                }]);
            }
        }
    }

    /// Asks for the text of the pages that are selected or can be.
    pub fn request_texts(&mut self, viewer: ViewerId) {
        let (Some((subtab, shown)), Some(view)) = (self.workspace.view(viewer), self.view(viewer))
        else {
            return;
        };
        let (document, revision) = (subtab.document, shown.revision);
        let mut pages: Vec<u32> = Vec::new();
        if subtab.tool == Tool::SelectText {
            pages.extend(view.visible_pages());
        }
        pages.extend(subtab.selection.iter().flat_map(|s| s.pages()));
        for page in pages {
            if let std::collections::hash_map::Entry::Vacant(entry) =
                self.texts.entry((document, revision, page))
            {
                entry.insert(None);
                self.send([ToWorker::Text {
                    document,
                    revision,
                    page,
                }]);
            }
        }
    }

    fn drop_texts(&mut self) {
        if self.texts.len() <= MAX_TEXTS {
            return;
        }
        let mut kept = HashSet::new();
        for viewer in self.workspace.viewers.keys() {
            if let (Some((subtab, _)), Some(view)) =
                (self.workspace.view(*viewer), self.view(*viewer))
            {
                kept.extend(view.visible_pages().map(|page| (subtab.document, page)));
            }
        }
        for subtab in self.workspace.subtabs.values() {
            let pages = subtab.selection.iter().flat_map(|s| s.pages());
            kept.extend(pages.map(|page| (subtab.document, page)));
        }
        self.texts
            .retain(|(id, _, page), text| text.is_none() || kept.contains(&(*id, *page)));
    }

    /// The glyphs of a page, once the worker sent them.
    pub fn text(&self, viewer: ViewerId, page: u32) -> Option<&[Glyph]> {
        let (subtab, _) = self.workspace.view(viewer)?;
        self.glyphs(subtab.document, page)
    }

    /// The page nearest to a position in a viewer, and the point before `Rotation`.
    pub fn page_point(&self, viewer: ViewerId, position: Pos2) -> Option<(u32, Pos2)> {
        let (subtab, document) = self.workspace.view(viewer)?;
        let (page, point) = self.view(viewer)?.nearest_page(position)?;
        let size = *document.pages.get(page as usize)?;
        let rotation = subtab.layout.rotation();
        Some((page, rotation.point_before(point.x, point.y, size).into()))
    }

    /// `None` until the text of the page is there, and for a page without text.
    pub fn caret(&self, viewer: ViewerId, (page, point): (u32, Pos2)) -> Option<Caret> {
        let index = selection::caret_at(self.text(viewer, page)?, point.x, point.y)?;
        Some(Caret { page, index })
    }

    pub fn selected_text(&self, viewer: ViewerId) -> String {
        let view = self.workspace.view(viewer);
        let selected = view.and_then(|(s, _)| Some((s.document, s.selection?)));
        selected.map_or_else(String::new, |(document, selection)| {
            self.text_of(document, selection).0
        })
    }

    /// Starts a search from the page shown in `viewer`. The worker runs one
    /// search at a time, so another running search ends here.
    pub fn find(&mut self, viewer: ViewerId, query: &str) -> Vec<Effect> {
        let Some((subtab, document)) = self.workspace.view(viewer) else {
            return Vec::new();
        };
        let (id, revision, first_page) = (subtab.document, document.revision, subtab.anchor.page);
        if document.state != DocumentState::Ready || document.pages.is_empty() {
            return Vec::new();
        }
        if query.is_empty() {
            self.stop_search(id);
            self.searches.remove(&id);
            return self.repaint_document(id);
        }
        for search in self.searches.values_mut() {
            if search.status == Status::Running {
                search.status = Status::Stopped;
            }
        }
        let request = self.tiles.new_request();
        self.searches.insert(id, Search::new(query.into(), request));
        self.send([ToWorker::Search {
            request,
            document: id,
            revision,
            query: query.into(),
            first_page,
        }]);
        self.repaint_document(id)
    }

    pub fn stop_search(&mut self, document: DocumentId) -> Vec<Effect> {
        let running = self.searches.get_mut(&document);
        let Some(search) = running.filter(|search| search.status == Status::Running) else {
            return Vec::new();
        };
        search.status = Status::Stopped;
        let request = search.request;
        self.send([ToWorker::StopSearch { request }]);
        vec![Effect::RepaintPanel]
    }

    /// Marks a match of the document in `viewer` and scrolls to it if needed.
    pub fn show_match(&mut self, viewer: ViewerId, place: search::Place) -> Vec<Effect> {
        let Some((subtab, _)) = self.workspace.view(viewer) else {
            return Vec::new();
        };
        let id = subtab.document;
        let Some(search) = self.searches.get_mut(&id) else {
            return Vec::new();
        };
        let rect = search.get(place).and_then(|found| found.rects.first());
        let Some(rect) = rect.copied() else {
            return Vec::new();
        };
        search.current = Some(place);
        let mut effects = self.repaint_document(id);
        effects.extend(self.reveal(viewer, place.0, rect));
        effects
    }

    /// Scrolls to a part of a page, before `Rotation`, unless it is visible.
    pub fn reveal(&mut self, viewer: ViewerId, page: u32, rect: PageRect) -> Vec<Effect> {
        let Some((subtab, document)) = self.workspace.view(viewer) else {
            return Vec::new();
        };
        let Some(size) = document.pages.get(page as usize) else {
            return Vec::new();
        };
        let turned = subtab.layout.rotation().rect(rect, *size);
        if self
            .view(viewer)
            .is_some_and(|view| view.shows(page, turned))
        {
            return Vec::new();
        }
        let destination = Destination {
            page,
            top: Some((rect.top - MATCH_MARGIN).max(0.0)),
        };
        let mut effects = self.apply(Command::GoTo {
            viewer,
            destination,
        });
        let scroll = self.view(viewer).and_then(|v| v.reveal(page, turned));
        if let Some((dx, dy)) = scroll {
            effects.extend(self.apply(Command::ScrollBy { viewer, dx, dy }));
        }
        effects
    }

    pub fn step_match(&mut self, viewer: ViewerId, forward: bool) -> Vec<Effect> {
        let place = self.workspace.view(viewer).and_then(|(subtab, _)| {
            let search = self.searches.get(&subtab.document)?;
            search.step(subtab.anchor.page, forward)
        });
        place.map_or_else(Vec::new, |place| self.show_match(viewer, place))
    }

    fn repaint_document(&self, document: DocumentId) -> Vec<Effect> {
        let viewers = self.workspace.viewers_of(document).into_iter();
        let mut effects: Vec<_> = viewers.map(Effect::RepaintViewer).collect();
        effects.push(Effect::RepaintPanel);
        effects
    }

    /// Opens what the last run had open.
    pub fn restore(&mut self, session: Session) -> Vec<Effect> {
        let sizes: Vec<_> = session.viewers.iter().map(|viewer| viewer.size).collect();
        let effects = self.apply(Command::Restore(session));
        let sizes = self.workspace.viewers.keys().zip(sizes);
        self.first_sizes = sizes
            .filter_map(|(viewer, size)| Some((*viewer, window_size(size?)?)))
            .collect();
        effects
    }

    pub fn session(&self) -> Session {
        let size = |viewer| {
            let screen = self.screens.get(&viewer).map(|screen| screen.window_size);
            let size = screen.or(self.first_sizes.get(&viewer).copied());
            size.map(<[f32; 2]>::from)
        };
        Session {
            panel: self.panel_size.map(<[f32; 2]>::from),
            ..self.workspace.session(size)
        }
    }

    /// Decides what a new worker loads again. `None` means that no worker helps.
    /// `Some(Some(_))` names a document that must not be loaded again.
    fn crashed(&mut self) -> Option<Option<DocumentId>> {
        let cause = self.working.take();
        let last = self.crashes.insert(cause, Instant::now());
        let again = last.is_some_and(|last| last.elapsed() < CRASH_LOOP);
        match (again, cause) {
            (true, None) => None,
            (true, cause) => Some(cause),
            (false, cause) => {
                let document = cause.and_then(|id| self.workspace.documents.get(&id));
                let cause = document.map_or("The PDF worker stopped".into(), |document| {
                    format!("{} stopped the PDF worker", file_name(&document.path))
                });
                self.error = Some(format!("{cause}. It was started again."));
                Some(None)
            }
        }
    }

    /// Everything that the lost worker was asked for is asked again.
    fn restarted(&mut self, worker: Sender<ToWorker>, failed: Option<DocumentId>) -> Vec<Effect> {
        self.worker = worker;
        self.tiles.forget();
        self.links.clear();
        self.texts.clear();
        for search in self.searches.values_mut() {
            if search.status == Status::Running {
                search.status = Status::Stopped;
            }
        }
        self.apply_now(Command::Reload { failed })
    }

    pub fn unlock(&mut self, document: DocumentId, password: Password) -> Vec<Effect> {
        self.passwords.insert(document, password);
        self.apply(Command::Retry(document))
    }

    fn receive(&mut self, message: FromWorker) -> Vec<Effect> {
        match message {
            FromWorker::Working { document } => {
                self.working = Some(document);
                Vec::new()
            }
            FromWorker::Opened {
                document,
                revision,
                file,
                pages,
            } => {
                let mut effects = self.apply(Command::Opened {
                    document,
                    revision,
                    pages,
                });
                for viewer in self.workspace.viewers_of(document) {
                    // A restored position stays as it was.
                    let view = self.workspace.view(viewer);
                    if view.is_none_or(|(subtab, _)| subtab.anchor != Anchor::page_top(0)) {
                        continue;
                    }
                    let (dx, dy) = (self.view(viewer).map_or(0.0, |v| v.center_row()), 0.0);
                    if dx != 0.0 {
                        effects.extend(self.apply(Command::ScrollBy { viewer, dx, dy }));
                    }
                }
                if self.is_current(document, revision) {
                    self.notes.entry(document).or_default().file = file;
                    effects.extend(self.load_notes(document));
                }
                effects
            }
            FromWorker::OpenFailed {
                document,
                revision,
                error,
            } => {
                let locked = error.needs_password();
                if locked {
                    self.passwords.remove(&document);
                }
                let mut effects = self.apply(Command::OpenFailed {
                    document,
                    revision,
                    error,
                });
                let shown = (self.workspace.target()).and_then(|v| self.workspace.view(v));
                if locked && shown.is_some_and(|(subtab, _)| subtab.document == document) {
                    self.focus_field = Some(Field::Password);
                    if !self.workspace.panel_visible {
                        effects.extend(self.apply(Command::ShowPanel));
                    }
                }
                effects
            }
            FromWorker::Outline {
                document,
                revision,
                items,
                labels,
            } => self.apply(Command::OutlineLoaded {
                document,
                revision,
                items,
                labels,
            }),
            FromWorker::Properties {
                document,
                revision,
                properties,
            } => {
                if let Some((id, asked, answer)) = &mut self.properties
                    && (*id, *asked) == (document, revision)
                {
                    *answer = Some(properties);
                }
                vec![Effect::RepaintPanel]
            }
            FromWorker::Links {
                document,
                revision,
                page,
                links,
            } => {
                // The entry is gone when the document was closed.
                if let Some(entry) = self.links.get_mut(&(document, revision, page)) {
                    *entry = Some(links);
                }
                let viewers = self.workspace.viewers_of(document).into_iter();
                viewers.map(Effect::RepaintViewer).collect()
            }
            FromWorker::Text {
                document,
                revision,
                page,
                glyphs,
            } => {
                let asked = self.chat_text(document, revision, page, &glyphs);
                // The entry is gone when the document was closed.
                if let Some(entry) = self.texts.get_mut(&(document, revision, page)) {
                    *entry = Some(glyphs);
                }
                self.drop_texts();
                let viewers = self.workspace.viewers_of(document).into_iter();
                let mut effects: Vec<_> = viewers.map(Effect::RepaintViewer).collect();
                if asked || self.excerpt.as_ref().is_some_and(|e| !e.complete) {
                    effects.push(Effect::RepaintPanel);
                }
                effects
            }
            FromWorker::Found {
                request,
                page,
                matches,
            } => self.update_search(request, |search| {
                search.pages.insert(page, matches);
            }),
            FromWorker::SearchDone {
                request,
                pages_without_text,
                limited,
            } => self.update_search(request, |search| {
                search.status = Status::Done {
                    pages_without_text,
                    limited,
                };
            }),
            FromWorker::Dropped { request } => {
                let tile = self.tiles.dropped(request);
                tile.map_or_else(Vec::new, |tile| self.repaint_tile(&tile))
            }
            FromWorker::Rendered { tile, rgba, .. } => {
                if !self.is_current(tile.document, tile.revision) {
                    return Vec::new();
                }
                let size = [tile.width as usize, tile.height as usize];
                if rgba.len() != size[0] * size[1] * 4 {
                    return self.render_failed(tile, "unexpected image size");
                }
                let image = ColorImage::from_rgba_premultiplied(size, &rgba);
                self.tiles.insert(tile, image);
                self.request_outline(tile.document, tile.revision);
                self.repaint_tile(&tile)
            }
            FromWorker::RenderFailed { tile, message, .. } => self.render_failed(tile, &message),
        }
    }

    pub fn is_current(&self, document: DocumentId, revision: Revision) -> bool {
        let document = self.workspace.documents.get(&document);
        document.is_some_and(|document| document.revision == revision)
    }

    /// Runs after the first tile, so chapters never delay the first page.
    fn request_outline(&mut self, document: DocumentId, revision: Revision) {
        if self.outlines_requested.insert((document, revision)) {
            self.send([ToWorker::Outline { document, revision }]);
        }
    }

    fn update_search(
        &mut self,
        request: reader_core::RequestId,
        change: impl FnOnce(&mut Search),
    ) -> Vec<Effect> {
        let mut searches = self.searches.iter_mut();
        // Answers that were on the way when the search stopped are not added.
        let Some((document, search)) =
            searches.find(|(_, s)| s.request == request && s.status == Status::Running)
        else {
            return Vec::new();
        };
        change(search);
        let document = *document;
        self.repaint_document(document)
    }

    fn repaint_tile(&self, tile: &TileKey) -> Vec<Effect> {
        let places = self.tiles.places_showing(tile).into_iter();
        let mut effects: Vec<_> = places
            .map(|place| match place {
                Place::Viewer(viewer) => Effect::RepaintViewer(viewer),
                Place::Thumbnails => Effect::RepaintPanel,
            })
            .collect();
        if self.tiles.thumbnails_missing() && !self.tiles.pages_pending() {
            effects.push(Effect::RepaintPanel);
        }
        effects
    }

    fn render_failed(&mut self, tile: TileKey, message: &str) -> Vec<Effect> {
        if !self.is_current(tile.document, tile.revision) {
            return Vec::new();
        }
        self.tiles.fail(tile);
        self.request_outline(tile.document, tile.revision);
        self.error = Some(format!("Page {} failed: {message}", tile.page + 1));
        vec![Effect::RepaintPanel]
    }

    /// What the root pass must rebuild windows for.
    fn windows(&self) -> Vec<(ViewerId, Option<DocumentId>)> {
        let viewers = self.workspace.viewers.keys();
        viewers
            .map(|viewer| {
                let view = self.workspace.view(*viewer);
                (*viewer, view.map(|(subtab, _)| subtab.document))
            })
            .collect()
    }
}

pub fn file_name(path: &Path) -> String {
    path.file_name()
        .unwrap_or(path.as_os_str())
        .to_string_lossy()
        .into_owned()
}

/// The printed label of a page, or its number.
pub fn page_label(document: &Document, page: u32) -> String {
    let label = document.labels.get(page as usize);
    label
        .filter(|label| !label.trim().is_empty())
        .cloned()
        .unwrap_or_else(|| (page + 1).to_string())
}

pub fn theme(night: NightMode) -> Theme {
    match night {
        NightMode::Off => Theme::Light,
        NightMode::On | NightMode::OriginalPages => Theme::Dark,
    }
}

pub struct Shared {
    state: Mutex<State>,
    wayland: bool,
}

impl Shared {
    pub fn new(
        worker: Sender<ToWorker>,
        store: Sender<ToStore>,
        services: UnboundedSender<ToServices>,
        wayland: bool,
    ) -> Self {
        Self {
            state: Mutex::new(State::new(worker, store, services)),
            wayland,
        }
    }

    pub fn lock(&self) -> MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    pub fn run(&self, ctx: &Context, command: Command) {
        let scrolls = matches!(command, Command::ScrollBy { .. });
        self.change(ctx, scrolls, |state| state.apply(command));
    }

    /// Runs a command that shows something. `None` means that no viewer was
    /// open when the action started, so it opens one.
    pub fn run_in(
        &self,
        ctx: &Context,
        viewer: Option<ViewerId>,
        command: impl FnOnce(ViewerId) -> Command,
    ) {
        self.update(ctx, |state| {
            let mut effects = Vec::new();
            if viewer.is_none() && state.workspace.target().is_none() {
                effects = state.apply(Command::OpenViewer);
            }
            if let Some(viewer) = viewer.or(state.workspace.target()) {
                effects.extend(state.apply(command(viewer)));
            }
            effects
        });
    }

    /// Receives worker messages on a thread, so they arrive even when the
    /// compositor stops asking a covered window for frames.
    ///
    /// A worker that ends is replaced.
    pub fn listen(
        self: &Arc<Self>,
        ctx: &Context,
        mut receiver: Receiver<FromWorker>,
        restart: Restart,
    ) {
        let (shared, ctx) = (Arc::clone(self), ctx.clone());
        thread::spawn(move || {
            loop {
                for message in &receiver {
                    shared.update(&ctx, |state| state.receive(message));
                }
                let mut state = shared.lock();
                if state.quitting {
                    return;
                }
                let decision = state.crashed();
                drop(state);
                let Some((failed, (sender, answers))) = decision.zip(restart().ok()) else {
                    break;
                };
                receiver = answers;
                shared.update(&ctx, |state| state.restarted(sender, failed));
            }
            let mut state = shared.lock();
            state.worker_lost = true;
            let viewers: Vec<_> = state.workspace.viewers.keys().copied().collect();
            drop(state);
            for viewer in viewers {
                ctx.request_repaint_of(viewport_id(viewer));
            }
            shared.fail(&ctx, WORKER_LOST.into());
        });
    }

    pub fn listen_store(self: &Arc<Self>, ctx: &Context, receiver: Receiver<FromStore>) {
        let (shared, ctx) = (Arc::clone(self), ctx.clone());
        thread::spawn(move || {
            for message in receiver {
                shared.update(&ctx, |state| state.receive_store(message));
            }
            shared.update(&ctx, State::store_lost);
        });
    }

    pub fn listen_services(self: &Arc<Self>, ctx: &Context, receiver: Receiver<FromServices>) {
        let (shared, ctx) = (Arc::clone(self), ctx.clone());
        thread::spawn(move || {
            for message in receiver {
                shared.update(&ctx, |state| state.receive_services(message));
            }
        });
    }

    /// Writes the session while the reader runs, so that a crash or the end of the
    /// desktop session loses little. No frame is needed for it.
    pub fn keep_session(self: &Arc<Self>, file: &Arc<SessionFile>) {
        let (shared, file) = (Arc::clone(self), Arc::clone(file));
        thread::spawn(move || {
            loop {
                thread::sleep(SESSION_INTERVAL);
                shared.save_session(&file);
            }
        });
    }

    pub fn save_session(&self, file: &SessionFile) {
        if let Err(error) = file.save(|| self.lock().session()) {
            eprintln!("The open documents were not saved: {error}");
        }
    }

    /// Also runs while the panel is covered.
    pub fn autosave(&self, ctx: &Context) {
        let wait = self.lock().autosave();
        if let Some(wait) = wait {
            ctx.request_repaint_after(wait);
        }
    }

    /// Opens a search in the browser.
    pub fn search_web(self: &Arc<Self>, ctx: &Context, query: &str) {
        self.browse(ctx, web::google(query));
    }

    /// Opens a page in the browser. This can take a while, so a thread does it.
    pub fn browse(self: &Arc<Self>, ctx: &Context, url: String) {
        let (shared, ctx) = (Arc::clone(self), ctx.clone());
        thread::spawn(move || {
            if let Err(error) = web::open(&url) {
                shared.fail(&ctx, error);
            }
        });
    }

    /// Makes an annotation and opens its note in the panel.
    pub fn write_note(
        &self,
        ctx: &Context,
        document: DocumentId,
        make: impl FnOnce(&mut State) -> (Vec<Effect>, Option<AnnotationId>),
    ) {
        let mut made = None;
        self.update(ctx, |state| {
            let (mut effects, id) = make(state);
            made = id.filter(|id| state.annotation(document, *id).is_some());
            if let Some(id) = made {
                let viewer = state.workspace.target();
                effects.extend(state.choose(viewer, Some((document, id))));
            }
            effects
        });
        if made.is_some() {
            self.focus_panel(ctx, Some(Field::Note));
        }
    }

    /// Resolves the path on a thread, because a slow disk must not block the windows.
    pub fn open(self: &Arc<Self>, ctx: &Context, viewer: Option<ViewerId>, path: PathBuf) {
        let (shared, ctx) = (Arc::clone(self), ctx.clone());
        thread::spawn(move || match path.canonicalize() {
            Ok(path) => shared.run_in(&ctx, viewer, |viewer| Command::Open { viewer, path }),
            Err(error) => shared.fail(&ctx, format!("{}: {error}", path.display())),
        });
    }

    /// Opens a file that another program chose, such as the file manager, and
    /// brings its window forward.
    pub fn open_from_outside(&self, ctx: &Context, path: &Path, token: Option<String>) {
        match path.canonicalize() {
            Ok(path) => self.run_in(ctx, None, |viewer| Command::Open { viewer, path }),
            Err(error) => {
                self.fail(ctx, format!("{}: {error}", path.display()));
                self.run(ctx, Command::ShowPanel);
            }
        }
        let state = self.lock();
        if state.workspace.panel_visible
            && let (Some(raise), Some(token)) = (&state.raise_panel, token)
        {
            raise(token);
        }
        if let Some(viewer) = state.workspace.target() {
            let send = |command| ctx.send_viewport_cmd_to(viewport_id(viewer), command);
            if self.wayland {
                // The viewer follows if the panel came forward. Otherwise the
                // task bar marks it.
                send(ViewportCommand::RequestUserAttention(
                    UserAttentionType::Informational,
                ));
            } else {
                send(ViewportCommand::Minimized(false));
                send(ViewportCommand::Focus);
            }
        }
    }

    /// Opens files that were dropped on the panel in the target viewer.
    pub fn open_dropped(self: &Arc<Self>, ctx: &Context, paths: impl Iterator<Item = PathBuf>) {
        for path in paths {
            let target = self.lock().workspace.target();
            self.open(ctx, target, path);
        }
    }

    /// Asks the root pass for a file dialog. Only it knows the window to attach it to.
    pub fn choose_file(&self, ctx: &Context, viewer: Option<ViewerId>) {
        self.lock().choose_file = Some(viewer);
        ctx.request_repaint_of(ViewportId::ROOT);
    }

    /// Opens the dialog that `choose_file` asked for, on its own thread.
    pub fn show_file_dialog(self: &Arc<Self>, ctx: &Context, frame: &eframe::Frame) {
        let mut state = self.lock();
        let Some(viewer) = state.choose_file.take() else {
            return;
        };
        if std::mem::replace(&mut state.choosing_file, true) {
            return;
        }
        let mut dialog = rfd::FileDialog::new()
            .set_title("Open PDF")
            .add_filter("PDF", &["pdf", "PDF"]);
        if state.workspace.panel_visible {
            dialog = dialog.set_parent(frame);
        }
        drop(state);
        let (shared, ctx) = (Arc::clone(self), ctx.clone());
        thread::spawn(move || {
            let path = dialog.pick_file();
            let mut state = shared.lock();
            state.choosing_file = false;
            // The viewer can be closed while the dialog is open.
            let viewer = viewer.filter(|viewer| state.workspace.viewers.contains_key(viewer));
            drop(state);
            if let Some(path) = path {
                shared.open(&ctx, viewer, path);
            }
        });
    }

    pub fn fail(&self, ctx: &Context, error: String) {
        self.lock().error = Some(error);
        ctx.request_repaint_of(ViewportId::ROOT);
    }

    pub fn update(&self, ctx: &Context, change: impl FnOnce(&mut State) -> Vec<Effect>) {
        self.change(ctx, false, change);
    }

    fn change(&self, ctx: &Context, scrolls: bool, change: impl FnOnce(&mut State) -> Vec<Effect>) {
        let mut state = self.lock();
        let before = (state.workspace.panel_visible, state.windows());
        let effects = change(&mut state);
        let visible = state.workspace.panel_visible;
        let windows_changed = before != (visible, state.windows());
        let quit = effects.contains(&Effect::Quit);
        state.quitting |= quit;
        let night = state.workspace.night;
        let leaving = state.leaving.is_some();
        drop(state);

        ctx.set_theme(theme(night));
        if leaving {
            // The hidden panel must show that quitting waits.
            ctx.request_repaint_after_for(PATIENCE, ViewportId::ROOT);
        }
        if before.0 != visible {
            self.show_panel(ctx, visible);
        }
        for effect in effects {
            match effect {
                Effect::RepaintViewer(viewer) => ctx.request_repaint_of(viewport_id(viewer)),
                // The root pass also creates, names and removes viewer windows.
                Effect::RepaintPanel if visible || windows_changed => {
                    let delay = if scrolls { PANEL_DELAY } else { Duration::ZERO };
                    ctx.request_repaint_after_for(delay, ViewportId::ROOT);
                }
                // Wayland offers no way to raise a window.
                Effect::RaiseViewer(viewer) if !self.wayland => {
                    ctx.send_viewport_cmd_to(viewport_id(viewer), ViewportCommand::Focus);
                }
                Effect::RaiseViewer(_)
                | Effect::RepaintPanel
                | Effect::LoadDocument { .. }
                | Effect::CloseDocument(_)
                | Effect::SaveAnnotations { .. } => {}
                Effect::Quit => {
                    ctx.send_viewport_cmd_to(ViewportId::ROOT, ViewportCommand::Close);
                }
            }
        }
    }

    /// Moves the keyboard to the panel, and to one of its fields if given.
    pub fn focus_panel(&self, ctx: &Context, field: Option<Field>) {
        self.run(ctx, Command::ShowPanel);
        let mut state = self.lock();
        state.focus_field = field;
        state.panel_entered = true;
        drop(state);
        self.focus(ctx, Side::Panel, ViewportId::ROOT);
    }

    pub fn focus_viewer(&self, ctx: &Context, viewer: ViewerId) {
        self.focus(ctx, Side::Viewer, viewport_id(viewer));
    }

    fn focus(&self, ctx: &Context, side: Side, window: ViewportId) {
        let keyboard = &mut self.lock().keyboard;
        keyboard.passing = keyboard.typed_in != side;
        if !self.wayland {
            ctx.send_viewport_cmd_to(window, ViewportCommand::Focus);
        }
        ctx.request_repaint_of(window);
    }

    /// Wayland cannot hide a window or restore a minimized one. There the hidden
    /// panel stays mapped, but transparent, undecorated and click-through.
    fn show_panel(&self, ctx: &Context, visible: bool) {
        let send = |command| ctx.send_viewport_cmd_to(ViewportId::ROOT, command);
        if self.wayland {
            send(ViewportCommand::Decorations(visible));
            send(ViewportCommand::MousePassthrough(!visible));
            if visible {
                send(ViewportCommand::RequestUserAttention(
                    UserAttentionType::Informational,
                ));
            }
        } else {
            send(ViewportCommand::Visible(visible));
            if visible {
                send(ViewportCommand::Focus);
            }
        }
    }

    /// Takes a closed viewer off the screen at once. The root pass that destroys
    /// it can be late when the compositor withholds frames from the panel.
    pub fn hide_closed_viewer(&self, ctx: &Context) {
        ctx.send_viewport_cmd(if self.wayland {
            ViewportCommand::Minimized(true)
        } else {
            ViewportCommand::Visible(false)
        });
    }
}

pub fn viewport_id(viewer: ViewerId) -> ViewportId {
    ViewportId::from_hash_of(("viewer", viewer.0))
}

#[cfg(test)]
mod tests {
    use super::*;
    use reader_core::protocol::FileId;
    use reader_core::{PageSize, RequestId, Rotation};
    use reader_services::unbounded_channel;
    use std::sync::mpsc::channel;

    fn opened() -> (State, Receiver<ToWorker>, ViewerId, DocumentId) {
        let (sender, receiver) = channel();
        let mut state = State::new(sender, channel().0, unbounded_channel().0);
        let viewer = state.workspace.target().unwrap();
        state.apply(Command::Open {
            viewer,
            path: "/a.pdf".into(),
        });
        let document = state.workspace.view(viewer).unwrap().0.document;
        assert!(matches!(receiver.recv().unwrap(), ToWorker::Open { .. }));
        let page = PageSize {
            width: 100.0,
            height: 100.0,
        };
        let effects = state.receive(FromWorker::Opened {
            document,
            revision: Revision(1),
            file: FileId::default(),
            pages: vec![page],
        });
        assert!(effects.contains(&Effect::RepaintViewer(viewer)));
        (state, receiver, viewer, document)
    }

    fn rendered(document: DocumentId, revision: u64) -> (TileKey, FromWorker) {
        let tile = TileKey {
            document,
            revision: Revision(revision),
            page: 0,
            rotation: Rotation::default(),
            colors: Colors::Original,
            scale_milli: 1000,
            x: 0,
            y: 0,
            width: 2,
            height: 2,
        };
        let request = RequestId(1);
        let rgba = vec![255; 16];
        (
            tile,
            FromWorker::Rendered {
                request,
                tile,
                rgba,
            },
        )
    }

    #[test]
    fn a_result_repaints_only_the_viewers_that_show_it() {
        let (mut state, _worker, viewer, document) = opened();
        state.apply(Command::OpenViewer);
        let (tile, message) = rendered(document, 1);
        state.tiles.show(viewer, vec![tile]);
        assert_eq!(state.receive(message), [Effect::RepaintViewer(viewer)]);
        assert!(state.tiles.texture(&Context::default(), &tile).is_some());
    }

    #[test]
    fn a_result_of_an_obsolete_revision_is_ignored() {
        let (mut state, _worker, viewer, document) = opened();
        let (tile, message) = rendered(document, 9);
        state.tiles.show(viewer, vec![tile]);
        assert!(state.receive(message).is_empty());
        assert!(state.tiles.texture(&Context::default(), &tile).is_none());
    }

    #[test]
    fn opening_after_the_worker_is_lost_reports_it() {
        let (mut state, worker, viewer, document) = opened();
        state.worker_lost = true;
        state.apply(Command::Open {
            viewer,
            path: "/b.pdf".into(),
        });
        assert_eq!(state.error.as_deref(), Some(WORKER_LOST));
        assert_eq!(state.workspace.view(viewer).unwrap().0.document, document);
        assert!(worker.try_recv().is_err());
    }

    #[test]
    fn a_closed_viewer_cancels_its_requests_and_frees_its_badge() {
        let (mut state, worker, viewer, document) = opened();
        state.apply(Command::OpenViewer);
        let second = state.workspace.target().unwrap();
        assert_eq!((state.badges[&viewer], state.badges[&second]), (1, 2));
        state.tiles.show(viewer, vec![rendered(document, 1).0]);
        state.apply(Command::CloseViewer(viewer));
        assert!(matches!(worker.recv().unwrap(), ToWorker::Cancel { .. }));
        assert_eq!(state.badges[&second], 2);
        state.apply(Command::OpenViewer);
        assert_eq!(state.badges[&state.workspace.target().unwrap()], 1);
    }
}
