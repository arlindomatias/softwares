//! State shared by all windows, and the only place that applies commands.

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::mpsc::{Receiver, Sender};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::thread;
use std::time::{Duration, Instant};

use eframe::egui::{ColorImage, Context, UserAttentionType, ViewportCommand, ViewportId};
use reader_core::ViewerId;
use reader_core::protocol::{FromWorker, ToWorker};
use reader_core::workspace::{Command, Effect, Workspace};

use crate::tiles::Tiles;

pub const WORKER_LOST: &str = "The PDF worker stopped. Restart the reader.";

pub struct State {
    pub workspace: Workspace,
    pub tiles: Tiles,
    /// Badge numbers. An open viewer keeps its number when another one closes.
    pub badges: BTreeMap<ViewerId, usize>,
    pub error: Option<String>,
    pub quitting: bool,
    /// Nothing can be opened or drawn any more.
    pub worker_lost: bool,
    viewer_closed: Option<Instant>,
    worker: Sender<ToWorker>,
}

impl State {
    pub fn new(worker: Sender<ToWorker>) -> Self {
        let mut state = Self {
            workspace: Workspace::new(),
            tiles: Tiles::default(),
            badges: BTreeMap::new(),
            error: None,
            quitting: false,
            worker_lost: false,
            viewer_closed: None,
            worker,
        };
        state.sync_viewers();
        state
    }

    /// Applies a command and sends its worker messages. Returns the window work.
    fn apply(&mut self, command: Command) -> Vec<Effect> {
        if matches!(command, Command::Open { .. }) {
            if self.worker_lost {
                self.error = Some(WORKER_LOST.into());
                return vec![Effect::RepaintPanel];
            }
            self.error = None;
        }
        let mut effects = self.workspace.apply(command);
        effects.retain(|effect| match effect {
            Effect::LoadDocument {
                document,
                revision,
                path,
            } => {
                self.send([ToWorker::Open {
                    document: *document,
                    revision: *revision,
                    path: path.clone(),
                }]);
                false
            }
            _ => true,
        });
        self.sync_viewers();
        effects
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

    fn receive(&mut self, message: FromWorker) -> Vec<Effect> {
        let tile = match message {
            FromWorker::Opened {
                document,
                revision,
                pages,
            } => {
                return self.apply(Command::Opened {
                    document,
                    revision,
                    pages,
                });
            }
            FromWorker::OpenFailed {
                document,
                revision,
                error,
            } => {
                return self.apply(Command::OpenFailed {
                    document,
                    revision,
                    error,
                });
            }
            FromWorker::Dropped { request } => self.tiles.dropped(request),
            FromWorker::Rendered { tile, rgba, .. } => {
                let documents = &self.workspace.documents;
                if documents.get(&tile.document).map(|d| d.revision) != Some(tile.revision) {
                    return Vec::new();
                }
                let size = [tile.width as usize, tile.height as usize];
                if rgba.len() == size[0] * size[1] * 4 {
                    let image = ColorImage::from_rgba_premultiplied(size, &rgba);
                    self.tiles.insert(tile, image);
                    Some(tile)
                } else {
                    return self.render_failed(tile, "unexpected image size");
                }
            }
            FromWorker::RenderFailed { tile, message, .. } => {
                return self.render_failed(tile, &message);
            }
        };
        tile.map(|tile| self.tiles.viewers_showing(&tile))
            .unwrap_or_default()
            .into_iter()
            .map(Effect::RepaintViewer)
            .collect()
    }

    fn render_failed(
        &mut self,
        tile: reader_core::protocol::TileKey,
        message: &str,
    ) -> Vec<Effect> {
        self.tiles.fail(tile);
        self.error = Some(format!("Page {} failed: {message}", tile.page + 1));
        vec![Effect::RepaintPanel]
    }
}

pub struct Shared {
    state: Mutex<State>,
    wayland: bool,
}

impl Shared {
    pub fn new(worker: Sender<ToWorker>, wayland: bool) -> Self {
        Self {
            state: Mutex::new(State::new(worker)),
            wayland,
        }
    }

    pub fn lock(&self) -> MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    pub fn run(&self, ctx: &Context, command: Command) {
        self.update(ctx, |state| state.apply(command));
    }

    /// Receives worker messages on a thread, so they arrive even when the
    /// compositor stops asking a covered window for frames.
    pub fn listen(self: &Arc<Self>, ctx: &Context, receiver: Receiver<FromWorker>) {
        let (shared, ctx) = (Arc::clone(self), ctx.clone());
        thread::spawn(move || {
            for message in receiver {
                shared.update(&ctx, |state| state.receive(message));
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

    /// Resolves the path on a thread, because a slow disk must not block the windows.
    pub fn open(self: &Arc<Self>, ctx: &Context, viewer: ViewerId, path: PathBuf) {
        let (shared, ctx) = (Arc::clone(self), ctx.clone());
        thread::spawn(move || match path.canonicalize() {
            Ok(path) => shared.run(&ctx, Command::Open { viewer, path }),
            Err(error) => shared.fail(&ctx, format!("{}: {error}", path.display())),
        });
    }

    fn fail(&self, ctx: &Context, error: String) {
        self.lock().error = Some(error);
        ctx.request_repaint_of(ViewportId::ROOT);
    }

    fn update(&self, ctx: &Context, change: impl FnOnce(&mut State) -> Vec<Effect>) {
        let mut state = self.lock();
        let before = (state.workspace.panel_visible, state.workspace.viewers.len());
        let effects = change(&mut state);
        let visible = state.workspace.panel_visible;
        let windows_changed = before != (visible, state.workspace.viewers.len());
        let quit = effects.contains(&Effect::Quit);
        state.quitting |= quit;
        drop(state);

        if before.0 != visible {
            self.show_panel(ctx, visible);
        }
        for effect in effects {
            match effect {
                Effect::RepaintViewer(viewer) => ctx.request_repaint_of(viewport_id(viewer)),
                // The root pass also creates and removes viewer windows.
                Effect::RepaintPanel if visible || windows_changed => {
                    ctx.request_repaint_of(ViewportId::ROOT);
                }
                Effect::RepaintPanel | Effect::LoadDocument { .. } => {}
                Effect::Quit => {
                    ctx.send_viewport_cmd_to(ViewportId::ROOT, ViewportCommand::Close);
                }
            }
        }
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
    use reader_core::protocol::TileKey;
    use reader_core::{DocumentId, PageSize, RequestId, Revision};
    use std::sync::mpsc::channel;

    fn opened() -> (State, Receiver<ToWorker>, ViewerId, DocumentId) {
        let (sender, receiver) = channel();
        let mut state = State::new(sender);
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
