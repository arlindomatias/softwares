//! Drives the panel and the viewers through egui with synthetic input. No window
//! opens. Controls are found by the names that screen readers get.

mod chat;
mod panel;
mod study;
mod viewer;

use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use eframe::App as _;
use eframe::egui::accesskit::Role;
use eframe::egui::{
    Context, Event, Key, Modifiers, MouseWheelUnit, PointerButton, Pos2, RawInput, Rect, Vec2,
    ViewportCommand, ViewportId, ViewportInfo, pos2, vec2,
};
use reader_core::layout::Anchor;
use reader_core::workspace::{Command, DocumentState};
use reader_core::{DocumentId, SubtabId, ViewerId};

use crate::app::App;
use crate::backend::start_fake;
use crate::fake_services::{self, Sent};
use crate::fake_store::{self, Faults};
use crate::state::{Shared, State, viewport_id};

const NONE: Modifiers = Modifiers::NONE;
const PANEL: ViewportId = ViewportId::ROOT;

struct Control {
    name: String,
    role: Role,
    rect: Rect,
}

struct Desk {
    ctx: Context,
    shared: Arc<Shared>,
    app: App,
    time: f64,
    sizes: BTreeMap<ViewportId, Vec2>,
    /// The named controls each window drew last.
    controls: BTreeMap<ViewportId, Vec<Control>>,
    windows: BTreeSet<ViewportId>,
    full_screen: BTreeSet<ViewportId>,
    /// The text copied last.
    copied: Option<String>,
    /// The texts that the panel drew last.
    labels: Vec<String>,
    /// The keys that `hold` changed, and the cursor of the last frame.
    held: Modifiers,
    cursor: eframe::egui::CursorIcon,
    faults: Arc<Faults>,
    sent: Arc<Sent>,
    store: Option<JoinHandle<()>>,
}

fn key_event(key: Key, modifiers: Modifiers) -> Vec<Event> {
    let event = |pressed| Event::Key {
        key,
        physical_key: None,
        pressed,
        repeat: false,
        modifiers,
    };
    vec![event(true), event(false)]
}

impl Desk {
    fn new(wayland: bool) -> Self {
        let backend = start_fake();
        let (store, faults) = fake_store::start();
        let (services, sent) = fake_services::start();
        let shared = Arc::new(Shared::new(
            backend.sender,
            store.sender,
            services.sender,
            wayland,
        ));
        shared.lock().translator.to = "EN-US";
        let ctx = Context::default();
        ctx.enable_accesskit();
        ctx.set_embed_viewports(false);
        crate::set_options(&ctx);
        shared.listen(&ctx, backend.receiver, backend.restart);
        shared.listen_store(&ctx, store.receiver);
        shared.listen_services(&ctx, services.receiver);
        Self {
            app: App::new(Arc::clone(&shared), None),
            ctx,
            shared,
            time: 0.0,
            sizes: BTreeMap::new(),
            controls: BTreeMap::new(),
            windows: BTreeSet::new(),
            full_screen: BTreeSet::new(),
            copied: None,
            labels: Vec::new(),
            held: NONE,
            cursor: Default::default(),
            faults,
            sent,
            store: Some(store.thread),
        }
    }

    /// One viewer that shows the document.
    fn open(path: &str) -> (Self, ViewerId) {
        let mut desk = Self::new(false);
        let viewer = desk.target();
        desk.load(viewer, path);
        (desk, viewer)
    }

    /// Two viewers with their own documents. The second one is the target.
    fn two_viewers() -> (Self, ViewerId, ViewerId) {
        let (mut desk, first) = Self::open("/a.pdf");
        desk.run(Command::OpenViewer);
        let second = desk.target();
        desk.load(second, "/b.pdf");
        (desk, first, second)
    }

    fn load(&mut self, viewer: ViewerId, path: &str) {
        self.run(Command::Open {
            viewer,
            path: path.into(),
        });
        self.wait(|state| {
            let mut documents = state.workspace.documents.values();
            documents.all(|d| d.state == DocumentState::Ready && d.outline.is_some())
        });
        self.settle();
    }

    fn run(&self, command: Command) {
        self.shared.run(&self.ctx, command);
    }

    fn state<T>(&self, read: impl FnOnce(&State) -> T) -> T {
        read(&self.shared.lock())
    }

    fn target(&self) -> ViewerId {
        self.state(|state| state.workspace.target().unwrap())
    }

    fn anchor(&self, viewer: ViewerId) -> Anchor {
        self.state(|state| state.workspace.view(viewer).unwrap().0.anchor)
    }

    /// One-based page and rounded offset.
    fn place(&self, viewer: ViewerId) -> (u32, f64) {
        let anchor = self.anchor(viewer);
        (anchor.page + 1, anchor.y.round())
    }

    fn zoom(&self, viewer: ViewerId) -> f64 {
        self.state(|state| state.view(viewer).unwrap().zoom())
    }

    fn subtab(&self, viewer: ViewerId) -> SubtabId {
        self.state(|state| state.workspace.viewers[&viewer].subtab.unwrap())
    }

    fn document(&self, viewer: ViewerId) -> DocumentId {
        self.state(|state| state.workspace.view(viewer).unwrap().0.document)
    }

    fn frame(&mut self, window: ViewportId, events: Vec<Event>) {
        self.time += 1.0 / 60.0;
        let viewer = self.state(|state| {
            let mut viewers = state.workspace.viewers.keys().copied();
            viewers.find(|viewer| viewport_id(*viewer) == window)
        });
        let default = if window == PANEL {
            vec2(440.0, 900.0)
        } else {
            vec2(900.0, 900.0)
        };
        let size = self.sizes.get(&window).copied().unwrap_or(default);
        let mut raw = RawInput {
            viewport_id: window,
            screen_rect: Some(Rect::from_min_size(Pos2::ZERO, size)),
            time: Some(self.time),
            focused: true,
            events,
            ..Default::default()
        };
        self.windows.insert(window);
        for id in &self.windows {
            let info = ViewportInfo {
                fullscreen: Some(self.full_screen.contains(id)),
                ..Default::default()
            };
            raw.viewports.insert(*id, info);
        }
        self.app.raw_input_hook(&self.ctx, &mut raw);
        let (app, shared) = (&mut self.app, &self.shared);
        let mut output = self.ctx.run_ui(raw, |ui| match viewer {
            Some(viewer) => crate::viewer::show(ui, shared, viewer),
            None => app.ui(ui, &mut eframe::Frame::_new_kittest()),
        });
        output.textures_delta.clear();
        for (id, window) in &output.viewport_output {
            for command in &window.commands {
                match command {
                    ViewportCommand::Fullscreen(true) => self.full_screen.insert(*id),
                    ViewportCommand::Fullscreen(false) => self.full_screen.remove(id),
                    _ => false,
                };
            }
        }
        self.cursor = output.platform_output.cursor_icon;
        for command in &output.platform_output.commands {
            if let eframe::egui::OutputCommand::CopyText(text) = command {
                self.copied = Some(text.clone());
            }
        }
        let update = output.platform_output.accesskit_update.unwrap();
        if window == PANEL {
            let texts = update.nodes.iter().filter_map(|(_, node)| node.value());
            self.labels = texts.map(str::to_owned).collect();
        }
        let controls = update.nodes.iter().filter_map(|(_, node)| {
            let bounds = node.bounds()?;
            Some(Control {
                name: node.label().unwrap_or_default().to_owned(),
                role: node.role(),
                rect: Rect::from_min_max(
                    pos2(bounds.x0 as f32, bounds.y0 as f32),
                    pos2(bounds.x1 as f32, bounds.y1 as f32),
                ),
            })
        });
        self.controls.insert(window, controls.collect());
    }

    /// Draws every open window.
    fn draw(&mut self) {
        self.frame(PANEL, vec![]);
        let viewers: Vec<_> = self.state(|s| s.workspace.viewers.keys().copied().collect());
        for viewer in viewers {
            self.frame(viewport_id(viewer), vec![]);
        }
    }

    fn settle(&mut self) {
        (0..4).for_each(|_| self.draw());
    }

    fn wait(&mut self, done: impl Fn(&State) -> bool) {
        let start = Instant::now();
        while !self.state(&done) {
            assert!(start.elapsed() < Duration::from_secs(10), "timeout");
            self.draw();
            std::thread::sleep(Duration::from_millis(1));
        }
    }

    fn control(&self, window: ViewportId, name: &str) -> Option<&Control> {
        // Menu entries end with their shortcut.
        let entry = format!("{name} Ctrl+");
        let named = |c: &&Control| c.name == name || c.name.starts_with(&entry);
        self.controls[&window].iter().find(named)
    }

    fn position(&self, window: ViewportId, name: &str) -> Pos2 {
        let control = self.control(window, name).unwrap_or_else(|| {
            let names = self.controls[&window].iter().map(|c| &c.name);
            panic!("{name} is not among {:?}", names.collect::<Vec<_>>())
        });
        control.rect.center()
    }

    fn hold(&mut self, window: ViewportId, modifiers: Modifiers) {
        self.held = modifiers;
        self.frame(window, vec![Event::ModifiersChanged(modifiers)]);
    }

    fn button(&mut self, window: ViewportId, pos: Pos2, button: PointerButton, pressed: bool) {
        let event = Event::PointerButton {
            pos,
            button,
            pressed,
            modifiers: self.held,
        };
        self.frame(window, vec![Event::PointerMoved(pos), event]);
    }

    fn click_at(&mut self, window: ViewportId, pos: Pos2, button: PointerButton) {
        self.button(window, pos, button, true);
        self.button(window, pos, button, false);
        // Clicks of tests must not add up to double clicks.
        self.time += 1.0;
        self.settle();
    }

    fn click(&mut self, window: ViewportId, name: &str) {
        let pos = self.position(window, name);
        self.click_at(window, pos, PointerButton::Primary);
    }

    fn menu(&mut self, window: ViewportId, name: &str, item: &str) {
        let pos = self.position(window, name);
        self.click_at(window, pos, PointerButton::Secondary);
        self.click(window, item);
    }

    /// Chooses an entry of the menu of the panel.
    fn menu_item(&mut self, item: &str) {
        self.click(PANEL, "Menu");
        self.click(PANEL, item);
    }

    /// The name of a submenu ends with its arrow.
    fn submenu(&mut self, name: &str) -> String {
        self.click(PANEL, "Menu");
        let controls = self.controls[&PANEL].iter();
        let mut names = controls.map(|c| c.name.clone());
        let found = names.find(|full| {
            let arrow = full.strip_prefix(name);
            arrow.is_some_and(|arrow| !arrow.starts_with(char::is_alphabetic))
        });
        let full = found.unwrap_or_else(|| panic!("{name} is not in the menu"));
        self.click(PANEL, &full);
        full
    }

    /// Chooses an entry of **View** in the menu of the panel.
    fn view_item(&mut self, item: &str) {
        self.submenu("View");
        self.click(PANEL, item);
    }

    fn drag(&mut self, window: ViewportId, from: Pos2, to: Pos2) {
        self.button(window, from, PointerButton::Primary, true);
        self.frame(window, vec![Event::PointerMoved(from + (to - from) / 2.0)]);
        self.frame(window, vec![Event::PointerMoved(to)]);
        self.button(window, to, PointerButton::Primary, false);
        self.time += 1.0;
    }

    fn key(&mut self, window: ViewportId, key: Key, modifiers: Modifiers) {
        self.frame(window, key_event(key, modifiers));
        self.settle();
    }

    fn text(&mut self, window: ViewportId, text: &str) {
        self.frame(window, vec![Event::Text(text.into())]);
    }

    fn wheel(&mut self, window: ViewportId, unit: MouseWheelUnit, y: f32, modifiers: Modifiers) {
        let event = Event::MouseWheel {
            unit,
            delta: vec2(0.0, y),
            phase: eframe::egui::TouchPhase::Move,
            modifiers,
            source: eframe::egui::MouseWheelSource::Unknown,
        };
        self.frame(window, vec![event]);
    }

    /// Lets the wheel animation end.
    fn coast(&mut self, window: ViewportId) {
        (0..60).for_each(|_| self.frame(window, vec![]));
    }

    fn command_key(&mut self, window: ViewportId, key: Key) {
        self.key(window, key, Modifiers::CTRL | Modifiers::COMMAND);
    }

    fn enter(&mut self, name: &str, text: &str) {
        self.click(PANEL, name);
        self.text(PANEL, text);
        self.key(PANEL, Key::Enter, NONE);
    }
}
