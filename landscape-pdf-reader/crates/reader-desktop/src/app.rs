//! The root viewport: the Control Panel and the list of viewer windows.

use std::sync::Arc;

use eframe::egui::{
    self, Button, Color32, Context, Key, Label, TextEdit, ViewportBuilder, ViewportCommand,
};
use reader_core::ViewerId;
use reader_core::protocol::OpenError;
use reader_core::workspace::{Command, DocumentState};

use crate::state::{Shared, viewport_id};
use crate::viewer::{self, Bench, ZOOM_STEP};

pub struct App {
    shared: Arc<Shared>,
    bench: Option<Bench>,
    was_focused: bool,
    /// The target when the pointer was last pressed in the panel.
    pressed: Option<ViewerId>,
    path: Field,
    page: Field,
}

/// Text being edited, and the target when editing started.
#[derive(Default)]
struct Field {
    text: String,
    viewer: Option<ViewerId>,
}

impl Field {
    /// Returns the viewer to act on when Enter is pressed.
    fn show(
        &mut self,
        ui: &mut egui::Ui,
        width: f32,
        hint: &str,
        target: Option<ViewerId>,
    ) -> (egui::Response, Option<ViewerId>) {
        let edit = TextEdit::singleline(&mut self.text).hint_text(hint);
        let response = ui.add_enabled(target.is_some(), edit.desired_width(width));
        // A click in a field that kept its focus also starts a new edit.
        if response.gained_focus() || response.clicked() {
            self.viewer = target;
        }
        let entered = response.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
        let viewer = self.viewer.filter(|_| entered);
        (response, viewer)
    }
}

impl App {
    pub fn new(shared: Arc<Shared>, bench: Option<Bench>) -> Self {
        Self {
            shared,
            bench,
            was_focused: true,
            pressed: None,
            path: Field::default(),
            page: Field::default(),
        }
    }

    fn show_viewers(&self, ctx: &Context) {
        let state = self.shared.lock();
        let viewers: Vec<_> = state
            .badges
            .iter()
            .map(|(viewer, badge)| {
                let name = state.workspace.view(*viewer).map_or_else(
                    || "Landscape PDF Reader".into(),
                    |(_, document)| file_name(&document.path),
                );
                (*viewer, format!("V{badge} - {name}"))
            })
            .collect();
        drop(state);
        for (viewer, title) in viewers {
            let (shared, bench) = (Arc::clone(&self.shared), self.bench);
            let builder = ViewportBuilder::default()
                .with_title(title)
                .with_inner_size([900.0, 900.0])
                .with_transparent(false);
            ctx.show_viewport_deferred(viewport_id(viewer), builder, move |ui, _| {
                viewer::show(ui, &shared, viewer, bench);
            });
        }
    }

    fn panel(&mut self, ui: &mut egui::Ui) {
        let ctx = ui.ctx().clone();
        let state = self.shared.lock();
        let current = state.workspace.target();
        let badges = state.badges.clone();
        let error = state.error.clone();
        drop(state);

        // A click acts on the viewer that was the target when the button went down.
        let clicking = ctx.input(|i| {
            if i.pointer.any_pressed() {
                self.pressed = current;
            }
            i.pointer.any_down() || i.pointer.any_released()
        });
        let target = if clicking { self.pressed } else { current };
        let mut command = None;

        ui.horizontal(|ui| {
            let open = ui.add_enabled(target.is_some(), Button::new("Open"));
            let (_, entered) = self
                .path
                .show(ui, f32::INFINITY, "Path of a PDF file", target);
            let viewer = entered.or(target.filter(|_| open.clicked()));
            if let Some(viewer) = viewer
                && !self.path.text.trim().is_empty()
            {
                self.shared.open(&ctx, viewer, self.path.text.trim().into());
            }
        });
        ui.horizontal(|ui| {
            ui.label("Target");
            for (viewer, badge) in &badges {
                let selected = current == Some(*viewer);
                if ui.selectable_label(selected, format!("V{badge}")).clicked() {
                    command = Some(Command::FocusViewer(*viewer));
                }
            }
            if ui.button("New viewer").clicked() {
                command = Some(Command::OpenViewer);
            }
        });
        ui.separator();

        let state = self.shared.lock();
        let view = target.and_then(|viewer| Some((viewer, state.workspace.view(viewer)?)));
        let status = match view {
            None => "No document".into(),
            Some((_, (_, document))) => {
                let name = file_name(&document.path);
                match &document.state {
                    DocumentState::Loading => format!("Opening {name}"),
                    DocumentState::Ready(layout) => {
                        format!("{name}, {} pages", layout.pages().len())
                    }
                    DocumentState::Failed(error) => format!("{name}: {}", describe(error)),
                }
            }
        };
        let ready = view.and_then(|(viewer, (subtab, document))| match &document.state {
            DocumentState::Ready(layout) if !layout.pages().is_empty() => Some((
                viewer,
                subtab.anchor.page + 1,
                layout.pages().len(),
                subtab.zoom,
            )),
            _ => None,
        });
        drop(state);

        ui.horizontal(|ui| {
            ui.add_enabled_ui(ready.is_some(), |ui| {
                let (page, total) = ready.map_or((0, 0), |(_, page, total, _)| (page, total));
                let zoom = ready.map_or(1.0, |(_, _, _, zoom)| zoom);
                let viewer = ready.map(|(viewer, ..)| viewer);
                let mut act = |clicked: bool, make: &dyn Fn(ViewerId) -> Command| {
                    if let Some(viewer) = viewer.filter(|_| clicked) {
                        command = Some(make(viewer));
                    }
                };
                act(ui.button("Previous").clicked(), &Command::PreviousPage);
                let (response, entered) = self.page.show(ui, 40.0, &page.to_string(), viewer);
                if let (Some(viewer), Ok(page)) = (entered, self.page.text.trim().parse::<u32>()) {
                    act(true, &|_| Command::GoToPage {
                        viewer,
                        page: page.saturating_sub(1),
                    });
                }
                if response.gained_focus() {
                    self.page.text.clear();
                } else if !response.has_focus() {
                    self.page.text = page.to_string();
                }
                ui.label(format!("/ {total}"));
                act(ui.button("Next").clicked(), &Command::NextPage);
                ui.separator();
                let set_zoom = |zoom| move |viewer| Command::SetZoom { viewer, zoom };
                act(ui.button("-").clicked(), &set_zoom(zoom / ZOOM_STEP));
                ui.label(format!("{:.0}%", zoom * 100.0));
                act(ui.button("+").clicked(), &set_zoom(zoom * ZOOM_STEP));
            });
        });
        ui.separator();

        ui.add(Label::new(status).wrap());
        if let Some(error) = error {
            ui.add(Label::new(egui::RichText::new(error).color(Color32::LIGHT_RED)).wrap());
        }
        if ui.button("Quit").clicked() {
            command = Some(Command::Quit);
        }
        if let Some(command) = command {
            self.shared.run(&ctx, command);
        }
    }
}

impl eframe::App for App {
    /// Also runs while the compositor sends the panel no frames.
    fn logic(&mut self, ctx: &Context, _: &mut eframe::Frame) {
        if ctx.input(|i| i.viewport().close_requested()) && !self.shared.lock().quitting {
            self.shared.run(ctx, Command::ClosePanel);
            if !self.shared.lock().quitting {
                ctx.send_viewport_cmd(ViewportCommand::CancelClose);
            }
        }
    }

    fn ui(&mut self, ui: &mut egui::Ui, _: &mut eframe::Frame) {
        let ctx = ui.ctx().clone();
        self.show_viewers(&ctx);

        let focused = ctx.input(|i| i.viewport().focused == Some(true));
        let gained_focus = focused && !self.was_focused;
        self.was_focused = focused;
        let state = self.shared.lock();
        let visible = state.workspace.panel_visible;
        let chosen = gained_focus && !state.viewer_just_closed();
        drop(state);
        if visible {
            egui::CentralPanel::default().show(ui, |ui| self.panel(ui));
        } else if chosen {
            // On Wayland the hidden panel can still be chosen in the task switcher.
            self.shared.run(&ctx, Command::ShowPanel);
        } else {
            viewer::forward_keys(&ctx, &self.shared);
        }
    }

    fn clear_color(&self, _: &egui::Visuals) -> [f32; 4] {
        [0.0; 4]
    }
}

fn file_name(path: &std::path::Path) -> String {
    path.file_name()
        .unwrap_or(path.as_os_str())
        .to_string_lossy()
        .into_owned()
}

fn describe(error: &OpenError) -> String {
    match error {
        OpenError::PasswordRequired => "a password is required".into(),
        OpenError::Unreadable(message) => format!("cannot be read, {message}"),
        OpenError::Malformed(message) => format!("not a valid PDF, {message}"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use eframe::egui::{Event, Modifiers, PointerButton, Pos2, RawInput, Rect, pos2, vec2};
    use std::time::{Duration, Instant};

    const PAGE: Pos2 = pos2(100.0, 76.0);
    const NEXT: Pos2 = pos2(182.0, 76.0);

    fn frame(app: &mut App, ctx: &Context, events: Vec<Event>) {
        let input = RawInput {
            screen_rect: Some(Rect::from_min_size(Pos2::ZERO, vec2(440.0, 260.0))),
            events,
            ..Default::default()
        };
        let mut output = ctx.run_ui(input, |ui| {
            egui::CentralPanel::default().show(ui, |ui| app.panel(ui));
        });
        output.textures_delta.clear();
    }

    fn button(app: &mut App, ctx: &Context, pos: Pos2, pressed: bool) {
        let click = Event::PointerButton {
            pos,
            button: PointerButton::Primary,
            pressed,
            modifiers: Modifiers::NONE,
        };
        frame(app, ctx, vec![Event::PointerMoved(pos), click]);
    }

    fn enter() -> Event {
        Event::Key {
            key: Key::Enter,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers: Modifiers::NONE,
        }
    }

    fn page(app: &App, viewer: ViewerId) -> u32 {
        let state = app.shared.lock();
        state.workspace.view(viewer).unwrap().0.anchor.page + 1
    }

    /// Two viewers with their own documents. The second one is the target.
    fn two_viewers() -> (App, Context, ViewerId, ViewerId) {
        let backend = crate::backend::start_fake();
        let shared = Arc::new(Shared::new(backend.sender, false));
        let ctx = Context::default();
        shared.listen(&ctx, backend.receiver);
        let target = || shared.lock().workspace.target().unwrap();
        let first = target();
        shared.run(&ctx, Command::OpenViewer);
        let second = target();
        for (viewer, path) in [(first, "/a.pdf"), (second, "/b.pdf")] {
            let path = path.into();
            shared.run(&ctx, Command::Open { viewer, path });
        }
        let start = Instant::now();
        let ready = |shared: &Shared| {
            let state = shared.lock();
            let mut documents = state.workspace.documents.values();
            documents.all(|d| matches!(d.state, DocumentState::Ready(_)))
        };
        while !ready(&shared) {
            assert!(start.elapsed() < Duration::from_secs(10), "timeout");
            std::thread::sleep(Duration::from_millis(1));
        }
        let mut app = App::new(shared, None);
        (0..3).for_each(|_| frame(&mut app, &ctx, vec![]));
        (app, ctx, first, second)
    }

    #[test]
    fn a_click_acts_on_the_viewer_that_was_the_target_when_it_started() {
        let (mut app, ctx, first, second) = two_viewers();
        button(&mut app, &ctx, NEXT, true);
        app.shared.run(&ctx, Command::FocusViewer(first));
        button(&mut app, &ctx, NEXT, false);
        assert_eq!((page(&app, first), page(&app, second)), (1, 2));
    }

    #[test]
    fn a_second_click_in_a_focused_field_takes_the_new_target() {
        let (mut app, ctx, first, second) = two_viewers();
        for viewer in [second, first] {
            app.shared.run(&ctx, Command::FocusViewer(viewer));
            button(&mut app, &ctx, PAGE, true);
            button(&mut app, &ctx, PAGE, false);
        }
        frame(&mut app, &ctx, vec![Event::Text("7".into())]);
        frame(&mut app, &ctx, vec![enter()]);
        assert_eq!((page(&app, first), page(&app, second)), (7, 1));
    }

    #[test]
    fn a_page_entry_acts_on_the_viewer_that_was_the_target_when_it_started() {
        let (mut app, ctx, first, second) = two_viewers();
        button(&mut app, &ctx, PAGE, true);
        button(&mut app, &ctx, PAGE, false);
        app.shared.run(&ctx, Command::FocusViewer(first));
        frame(&mut app, &ctx, vec![Event::Text("7".into())]);
        frame(&mut app, &ctx, vec![enter()]);
        assert_eq!((page(&app, first), page(&app, second)), (1, 7));
    }
}
