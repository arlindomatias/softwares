//! One viewer window: the page surface and its input.

use std::io::Write;

use eframe::egui::{
    self, Color32, Context, Event, Key, KeyboardShortcut, Modifiers, PointerButton, Rect, Sense,
    TextureId, Vec2, pos2, vec2,
};
use reader_core::ViewerId;
use reader_core::protocol::TileKey;
use reader_core::workspace::{Command, DocumentState};

use crate::state::{Shared, State, WORKER_LOST, viewport_id};
use crate::tiles::CACHE_BYTES;
use crate::view::View;

pub const SHOW_PANEL: KeyboardShortcut =
    KeyboardShortcut::new(Modifiers::CTRL.plus(Modifiers::SHIFT), Key::P);
pub const ZOOM_STEP: f64 = 1.25;
const ARROW_STEP: f32 = 40.0;
/// Part of the viewer height that Page Up and Page Down move.
const PAGE_STEP: f32 = 0.9;

/// Measures the first complete frame of one viewer, then ends the process.
#[derive(Clone, Copy)]
pub struct Bench(pub ViewerId);

#[derive(Debug, PartialEq)]
enum Action {
    /// Logical pixels, positive to the right and down.
    Scroll(f64, f64),
    Zoom(f64),
    ShowPanel,
}

fn key_action(key: Key, modifiers: Modifiers, height: f32) -> Option<Action> {
    if modifiers.command && modifiers.shift && key == SHOW_PANEL.logical_key {
        return Some(Action::ShowPanel);
    }
    if modifiers.command {
        return match key {
            Key::Plus | Key::Equals => Some(Action::Zoom(ZOOM_STEP)),
            Key::Minus => Some(Action::Zoom(1.0 / ZOOM_STEP)),
            _ => None,
        };
    }
    if modifiers.alt {
        return None;
    }
    let (arrow, page) = (f64::from(ARROW_STEP), f64::from(height * PAGE_STEP));
    let (dx, dy) = match key {
        Key::ArrowUp => (0.0, -arrow),
        Key::ArrowDown => (0.0, arrow),
        Key::ArrowLeft => (-arrow, 0.0),
        Key::ArrowRight => (arrow, 0.0),
        Key::PageUp => (0.0, -page),
        Key::PageDown => (0.0, page),
        Key::Home => (0.0, f64::NEG_INFINITY),
        Key::End => (0.0, f64::INFINITY),
        _ => return None,
    };
    Some(Action::Scroll(dx, dy))
}

/// Keyboard, wheel and pinch input of this frame.
fn read_actions(ctx: &Context, height: f32) -> Vec<Action> {
    let typing = ctx.text_edit_focused();
    ctx.input(|input| {
        let mut actions = Vec::new();
        for event in &input.events {
            if let Event::Key {
                key,
                pressed: true,
                modifiers,
                ..
            } = event
                && !typing
            {
                actions.extend(key_action(*key, *modifiers, height));
            }
        }
        let wheel = input.smooth_scroll_delta();
        actions.push(Action::Scroll(-f64::from(wheel.x), -f64::from(wheel.y)));
        actions.push(Action::Zoom(f64::from(input.zoom_delta())));
        actions
    })
}

/// Turns the actions of one frame into at most one scroll and one zoom command.
fn commands(
    state: &State,
    viewer: ViewerId,
    actions: &[Action],
    size: Vec2,
    pixels_per_point: f32,
) -> Vec<Command> {
    let (mut dx, mut dy, mut factor) = (0.0, 0.0, 1.0);
    let mut commands = Vec::new();
    for action in actions {
        match action {
            Action::Scroll(x, y) => (dx, dy) = (dx + x, dy + y),
            Action::Zoom(by) => factor *= by,
            Action::ShowPanel => commands.push(Command::ShowPanel),
        }
    }
    // Home and End in the same frame cancel each other.
    if dy.is_nan() {
        dy = 0.0;
    }
    let Some((subtab, document)) = state.workspace.view(viewer) else {
        return commands;
    };
    if let DocumentState::Ready(layout) = &document.state
        && !layout.pages().is_empty()
    {
        let view = View::new(layout, subtab.anchor, subtab.zoom, size, pixels_per_point);
        if let Some((dx, dy)) = view.scroll_by(dx, dy) {
            commands.push(Command::ScrollBy { viewer, dx, dy });
        }
        if factor != 1.0 {
            let zoom = subtab.zoom * factor;
            commands.push(Command::SetZoom { viewer, zoom });
        }
    }
    commands
}

/// On Wayland the hidden panel can hold the keyboard focus. Its keys then act on
/// the target viewer.
pub fn forward_keys(ctx: &Context, shared: &Shared) {
    let state = shared.lock();
    let Some(viewer) = state.workspace.target() else {
        return;
    };
    let id = viewport_id(viewer);
    let (size, ratio) = ctx.input_for(id, |i| (i.viewport_rect().size(), i.pixels_per_point()));
    let actions = read_actions(ctx, size.y);
    let commands = commands(&state, viewer, &actions, size, ratio);
    drop(state);
    for command in commands {
        shared.run(ctx, command);
    }
}

pub fn show(ui: &mut egui::Ui, shared: &Shared, viewer: ViewerId, bench: Option<Bench>) {
    let ctx = ui.ctx().clone();
    let area = ui.max_rect();
    ui.painter().rect_filled(area, 0.0, Color32::from_gray(90));
    if !shared.lock().workspace.viewers.contains_key(&viewer) {
        return;
    }
    if ctx.input(|i| i.viewport().close_requested()) {
        shared.hide_closed_viewer(&ctx);
        shared.run(&ctx, Command::CloseViewer(viewer));
        return;
    }

    let used = ctx.input(|i| {
        i.pointer.any_pressed()
            || (i.events.iter()).any(|e| matches!(e, Event::Key { pressed: true, .. }))
    });
    if used {
        shared.run(&ctx, Command::FocusViewer(viewer));
    }

    let mut actions = read_actions(&ctx, area.height());
    let surface = ui.interact(area, ui.scope_id().with("page"), Sense::click_and_drag());
    if surface.dragged_by(PointerButton::Primary) {
        let drag = surface.drag_delta();
        actions.push(Action::Scroll(-f64::from(drag.x), -f64::from(drag.y)));
    }
    surface.context_menu(|ui| {
        let shortcut = ui.ctx().format_shortcut(&SHOW_PANEL);
        let button = egui::Button::new("Show Control Panel").shortcut_text(shortcut);
        if ui.add(button).clicked() {
            actions.push(Action::ShowPanel);
            ui.close();
        }
    });
    let pixels_per_point = ctx.pixels_per_point();
    let commands = commands(
        &shared.lock(),
        viewer,
        &actions,
        area.size(),
        pixels_per_point,
    );
    for command in commands {
        shared.run(&ctx, command);
    }

    let complete = draw(ui, &mut shared.lock(), viewer, area);
    if bench.is_some_and(|bench| bench.0 == viewer) {
        let failed = matches!(
            shared.lock().workspace.view(viewer),
            Some((_, document)) if matches!(document.state, DocumentState::Failed(_))
        );
        if failed {
            eprintln!("The document could not be opened.");
            std::process::exit(1);
        }
        report_first_page(&ctx, complete);
    }
}

/// Draws the visible pages. Returns whether every visible tile was drawn.
fn draw(ui: &egui::Ui, state: &mut State, viewer: ViewerId, area: Rect) -> bool {
    let ctx = ui.ctx();
    let State {
        workspace, tiles, ..
    } = state;
    let mut complete = false;
    let mut wanted = Vec::new();
    if let Some((subtab, document)) = workspace.view(viewer) {
        match &document.state {
            DocumentState::Ready(layout) if !layout.pages().is_empty() => {
                let view = View::new(
                    layout,
                    subtab.anchor,
                    subtab.zoom,
                    area.size(),
                    ctx.pixels_per_point(),
                );
                wanted = view.visible_tiles(subtab.document, document.revision);
                complete = !wanted.is_empty();
                for page in view.visible_pages() {
                    let rect = view.page_rect(page).translate(area.min.to_vec2());
                    ui.painter().rect_filled(rect, 0.0, Color32::WHITE);
                }
                let mut stretched = Vec::new();
                let mut sharp = Vec::new();
                for tile in &wanted {
                    if let Some(texture) = tiles.texture(ctx, tile) {
                        sharp.push((*tile, texture));
                        continue;
                    }
                    complete = false;
                    if stretched
                        .last()
                        .is_none_or(|(t, _): &(TileKey, _)| t.page != tile.page)
                    {
                        for other in tiles.other_scales(tile) {
                            if let Some(texture) = tiles.texture(ctx, &other) {
                                stretched.push((other, texture));
                            }
                        }
                    }
                }
                for (tile, texture) in stretched.into_iter().chain(sharp) {
                    let rect = view.tile_rect(&tile).translate(area.min.to_vec2());
                    paint(ui, texture, rect);
                }
            }
            DocumentState::Ready(_) => message(ui, area, "This PDF has no pages"),
            DocumentState::Loading => message(ui, area, "Opening..."),
            DocumentState::Failed(_) => message(ui, area, "This PDF could not be opened"),
        }
    }
    if state.worker_lost {
        let bar = Rect::from_min_size(area.min, vec2(area.width(), 40.0));
        ui.painter().rect_filled(bar, 0.0, Color32::DARK_RED);
        message(ui, bar, WORKER_LOST);
    }
    let messages = tiles.show(viewer, wanted);
    tiles.evict(CACHE_BYTES);
    state.send(messages);
    complete
}

fn paint(ui: &egui::Ui, texture: TextureId, rect: Rect) {
    let whole = Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0));
    ui.painter().image(texture, rect, whole, Color32::WHITE);
}

fn message(ui: &egui::Ui, area: Rect, text: &str) {
    ui.painter().text(
        area.min + vec2(area.width() / 2.0, area.height() / 2.0),
        egui::Align2::CENTER_CENTER,
        text,
        egui::FontId::proportional(16.0),
        Color32::WHITE,
    );
}

/// The next pass starts after the complete frame was presented.
fn report_first_page(ctx: &Context, complete: bool) {
    let id = egui::Id::unique("first page drawn");
    if ctx.data(|data| data.get_temp::<bool>(id)).is_some() {
        println!("{{\"event\":\"first_page\"}}");
        let _ = std::io::stdout().flush();
        std::process::exit(0);
    }
    if complete {
        ctx.data_mut(|data| data.insert_temp(id, true));
        ctx.request_repaint();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;
    use std::sync::Arc;
    use std::time::{Duration, Instant};

    /// A viewer driven through egui without a window.
    struct Window {
        ctx: Context,
        shared: Arc<Shared>,
        viewer: ViewerId,
        time: f64,
    }

    impl Window {
        fn new() -> Self {
            let backend = crate::backend::start_fake();
            let shared = Arc::new(Shared::new(backend.sender, false));
            let ctx = Context::default();
            shared.listen(&ctx, backend.receiver);
            let viewer = shared.lock().workspace.target().unwrap();
            let path = Path::new("/fake.pdf").into();
            shared.run(&ctx, Command::Open { viewer, path });
            let mut window = Self {
                ctx,
                shared,
                viewer,
                time: 0.0,
            };
            window.wait(|window| {
                window.frame(vec![]);
                window.anchor().is_some()
            });
            window
        }

        fn wait(&mut self, mut done: impl FnMut(&mut Self) -> bool) {
            let start = Instant::now();
            while !done(self) {
                assert!(start.elapsed() < Duration::from_secs(10), "timeout");
                std::thread::sleep(Duration::from_millis(1));
            }
        }

        fn frame(&mut self, events: Vec<Event>) {
            self.time += 1.0 / 60.0;
            let input = egui::RawInput {
                screen_rect: Some(Rect::from_min_size(pos2(0.0, 0.0), vec2(900.0, 900.0))),
                time: Some(self.time),
                events,
                ..Default::default()
            };
            let mut output = self
                .ctx
                .run_ui(input, |ui| show(ui, &self.shared, self.viewer, None));
            output.textures_delta.clear();
        }

        /// Page and rounded offset, once the document is ready.
        fn anchor(&self) -> Option<(u32, f64)> {
            let state = self.shared.lock();
            let (subtab, document) = state.workspace.view(self.viewer)?;
            matches!(document.state, DocumentState::Ready(_))
                .then_some((subtab.anchor.page, subtab.anchor.y.round()))
        }

        fn zoom(&self) -> f64 {
            let state = self.shared.lock();
            state.workspace.view(self.viewer).unwrap().0.zoom
        }

        fn press(&mut self, key: Key, modifiers: Modifiers) {
            let event = |pressed| Event::Key {
                key,
                physical_key: None,
                pressed,
                repeat: false,
                modifiers,
            };
            self.frame(vec![event(true), event(false)]);
        }

        fn button(&mut self, pos: egui::Pos2, button: PointerButton, pressed: bool) {
            self.frame(vec![
                Event::PointerMoved(pos),
                Event::PointerButton {
                    pos,
                    button,
                    pressed,
                    modifiers: Modifiers::NONE,
                },
            ]);
        }
    }

    #[test]
    fn keys_scroll_and_zoom() {
        let mut window = Window::new();
        window.press(Key::ArrowDown, Modifiers::NONE);
        assert_eq!(window.anchor(), Some((0, 30.0)));
        window.press(Key::End, Modifiers::NONE);
        assert_eq!(window.anchor().unwrap().0, 11);
        window.press(Key::Home, Modifiers::NONE);
        assert_eq!(window.anchor(), Some((0, 0.0)));
        let press = |key| Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers: Modifiers::NONE,
        };
        window.frame(vec![press(Key::Home), press(Key::End)]);
        assert_eq!(window.anchor(), Some((0, 0.0)));
        window.press(Key::PageDown, Modifiers::NONE);
        assert_eq!(window.anchor(), Some((0, 608.0)));
        window.press(Key::Plus, Modifiers::COMMAND);
        assert_eq!(window.zoom(), 1.25);
        window.press(Key::Minus, Modifiers::COMMAND);
        assert_eq!(window.zoom(), 1.0);
    }

    #[test]
    fn keys_of_the_hidden_panel_reach_the_target_viewer() {
        let window = Window::new();
        let event = Event::Key {
            key: Key::ArrowDown,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers: Modifiers::NONE,
        };
        let input = egui::RawInput {
            events: vec![event],
            ..Default::default()
        };
        let mut output = window
            .ctx
            .run_ui(input, |ui| forward_keys(ui.ctx(), &window.shared));
        output.textures_delta.clear();
        assert_eq!(window.anchor(), Some((0, 30.0)));
    }

    #[test]
    fn dragging_moves_the_page() {
        let mut window = Window::new();
        window.button(pos2(400.0, 500.0), PointerButton::Primary, true);
        window.frame(vec![Event::PointerMoved(pos2(400.0, 420.0))]);
        window.button(pos2(400.0, 420.0), PointerButton::Primary, false);
        assert_eq!(window.anchor(), Some((0, 60.0)));
    }

    #[test]
    fn the_wheel_scrolls_and_zooms_with_ctrl() {
        let mut window = Window::new();
        let wheel = |modifiers, y| Event::MouseWheel {
            unit: egui::MouseWheelUnit::Point,
            delta: vec2(0.0, y),
            phase: egui::TouchPhase::Move,
            modifiers,
            source: egui::MouseWheelSource::Unknown,
        };
        window.frame(vec![Event::PointerMoved(pos2(400.0, 400.0))]);
        window.frame(vec![wheel(Modifiers::NONE, -200.0)]);
        (0..60).for_each(|_| window.frame(vec![]));
        assert!((window.anchor().unwrap().1 - 150.0).abs() < 1.0);
        assert_eq!(window.zoom(), 1.0);
        window.frame(vec![wheel(Modifiers::COMMAND, 100.0)]);
        (0..60).for_each(|_| window.frame(vec![]));
        assert!(window.zoom() > 1.1);
    }

    #[test]
    fn clicks_and_keys_target_the_viewer_but_hovering_does_not() {
        let mut window = Window::new();
        let first = window.viewer;
        let target = |window: &Window| window.shared.lock().workspace.target();
        let refocus = |window: &Window| {
            let state = window.shared.lock();
            let second = state.workspace.viewers.keys().find(|v| **v != first);
            let second = *second.unwrap();
            drop(state);
            window.shared.run(&window.ctx, Command::FocusViewer(second));
        };
        window.shared.run(&window.ctx, Command::OpenViewer);
        window.frame(vec![Event::PointerMoved(pos2(100.0, 100.0))]);
        assert_ne!(target(&window), Some(first));
        window.button(pos2(100.0, 100.0), PointerButton::Primary, true);
        assert_eq!(target(&window), Some(first));
        window.button(pos2(100.0, 100.0), PointerButton::Primary, false);
        refocus(&window);
        window.press(Key::ArrowDown, Modifiers::NONE);
        assert_eq!(target(&window), Some(first));
    }

    #[test]
    fn the_shortcut_and_the_context_menu_show_the_panel() {
        let mut window = Window::new();
        let visible = |window: &Window| window.shared.lock().workspace.panel_visible;
        window.shared.run(&window.ctx, Command::ClosePanel);
        assert!(!visible(&window));
        window.press(Key::P, Modifiers::COMMAND | Modifiers::SHIFT);
        assert!(visible(&window));

        window.shared.run(&window.ctx, Command::ClosePanel);
        window.button(pos2(100.0, 100.0), PointerButton::Secondary, true);
        window.button(pos2(100.0, 100.0), PointerButton::Secondary, false);
        (0..5).for_each(|_| window.frame(vec![]));
        window.button(pos2(120.0, 118.0), PointerButton::Primary, true);
        window.button(pos2(120.0, 118.0), PointerButton::Primary, false);
        assert!(visible(&window));
    }

    #[test]
    fn every_visible_tile_arrives_and_late_scales_are_replaced() {
        let mut window = Window::new();
        let complete = |window: &mut Window| {
            window.frame(vec![]);
            let (shared, viewer) = (Arc::clone(&window.shared), window.viewer);
            let mut done = false;
            let area = Rect::from_min_size(pos2(0.0, 0.0), vec2(900.0, 900.0));
            let mut output = window.ctx.run_ui(egui::RawInput::default(), |ui| {
                done = draw(ui, &mut shared.lock(), viewer, area);
            });
            output.textures_delta.clear();
            done
        };
        window.wait(complete);
        for zoom in [0.3, 2.0, 5.0] {
            let viewer = window.viewer;
            window
                .shared
                .run(&window.ctx, Command::SetZoom { viewer, zoom });
            window.wait(complete);
        }
    }

    #[test]
    fn alt_and_unknown_keys_do_nothing() {
        assert_eq!(key_action(Key::ArrowDown, Modifiers::ALT, 100.0), None);
        assert_eq!(key_action(Key::A, Modifiers::NONE, 100.0), None);
    }
}
