//! The root viewport: the Control Panel and the list of viewer windows.

use std::sync::Arc;

use eframe::egui::{self, Context, RawInput, ViewportBuilder, ViewportCommand, ViewportId};
use reader_core::workspace::Command;

use crate::WaylandDrops;
use crate::bench;
use crate::input;
use crate::notes::PATIENCE;
use crate::panel::Panel;
use crate::state::{Shared, file_name, viewport_id};
use crate::viewer;

pub struct App {
    shared: Arc<Shared>,
    panel: Panel,
    was_focused: bool,
    /// Stops listening when the windows close.
    _drops: Option<WaylandDrops>,
}

impl App {
    pub fn new(shared: Arc<Shared>, drops: Option<WaylandDrops>) -> Self {
        Self {
            shared,
            panel: Panel::default(),
            was_focused: true,
            _drops: drops,
        }
    }

    fn show_viewers(&self, ctx: &Context) {
        let state = self.shared.lock();
        let viewers: Vec<_> = state
            .badges
            .iter()
            .map(|(viewer, badge)| {
                let size = state.first_sizes.get(viewer).copied();
                let name = state.workspace.view(*viewer).map_or_else(
                    || "Landscape PDF Reader".into(),
                    |(_, document)| file_name(&document.path),
                );
                let size = size.unwrap_or(egui::vec2(900.0, 900.0));
                (*viewer, format!("V{badge} - {name}"), size)
            })
            .collect();
        drop(state);
        for (viewer, title, size) in viewers {
            let shared = Arc::clone(&self.shared);
            let builder = ViewportBuilder::default()
                .with_title(title)
                .with_app_id(crate::APP_ID)
                .with_inner_size(size)
                .with_transparent(false);
            ctx.show_viewport_deferred(viewport_id(viewer), builder, move |ui, _| {
                viewer::show(ui, &shared, viewer);
            });
        }
    }
}

impl eframe::App for App {
    /// Runs before the pass of every window.
    fn raw_input_hook(&mut self, ctx: &Context, raw: &mut RawInput) {
        bench::send_input(&self.shared, ctx, raw);
        input::route_keys(&self.shared, ctx, raw);
        input::set_wheel_speed(&self.shared, ctx, raw);
    }

    /// Also runs while the compositor sends the panel no frames.
    fn logic(&mut self, ctx: &Context, frame: &mut eframe::Frame) {
        self.shared.show_file_dialog(ctx, frame);
        self.shared.autosave(ctx);
        let state = self.shared.lock();
        let slow = (state.leaving.as_ref()).is_some_and(|l| l.since.elapsed() >= PATIENCE);
        let unseen = slow && !state.workspace.panel_visible;
        drop(state);
        if unseen {
            self.shared.run(ctx, Command::ShowPanel);
        }
        if ctx.input(|i| i.viewport().close_requested()) && !self.shared.lock().quitting {
            self.shared.run(ctx, Command::ClosePanel);
            if !self.shared.lock().quitting {
                ctx.send_viewport_cmd(ViewportCommand::CancelClose);
            }
        }
    }

    fn ui(&mut self, ui: &mut egui::Ui, _: &mut eframe::Frame) {
        let ctx = ui.ctx().clone();
        bench::panel_started(&self.shared);
        input::close_left_menu(&self.shared, &ctx);
        self.show_viewers(&ctx);
        let dropped = ctx.input(|i| i.raw.dropped_files.clone());
        self.shared
            .open_dropped(&ctx, dropped.into_iter().map(|file| file.path().to_owned()));

        let focused = ctx.input(|i| i.viewport().focused == Some(true));
        let gained_focus = focused && !self.was_focused;
        self.was_focused = focused;
        let mut state = self.shared.lock();
        state.keyboard.sorted.remove(&ViewportId::ROOT);
        state.panel_size = Some(ui.max_rect().size());
        let visible = state.workspace.panel_visible;
        let chosen = gained_focus && !state.viewer_just_closed();
        drop(state);
        if visible {
            // The panel sets its own margins, because the sidebar has none.
            let frame = egui::Frame::new().fill(ui.visuals().panel_fill);
            let area = egui::CentralPanel::default().frame(frame);
            area.show(ui, |ui| self.panel.show(ui, &self.shared));
        } else if chosen {
            // On Wayland the hidden panel can still be chosen in the task switcher.
            self.shared.run(&ctx, Command::ShowPanel);
        }
        bench::panel_ended(&self.shared, &ctx);
    }

    fn clear_color(&self, _: &egui::Visuals) -> [f32; 4] {
        [0.0; 4]
    }
}
