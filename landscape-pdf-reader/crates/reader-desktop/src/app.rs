//! The root viewport: the Control Panel and the list of viewer windows.

use std::sync::Arc;

use eframe::egui::{self, Context, RawInput, ViewportBuilder, ViewportCommand, ViewportId};
use reader_core::workspace::Command;

use crate::input;
use crate::panel::Panel;
use crate::state::{Shared, file_name, viewport_id};
use crate::viewer;

pub struct App {
    shared: Arc<Shared>,
    panel: Panel,
    was_focused: bool,
}

impl App {
    pub fn new(shared: Arc<Shared>) -> Self {
        Self {
            shared,
            panel: Panel::default(),
            was_focused: true,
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
            let shared = Arc::clone(&self.shared);
            let builder = ViewportBuilder::default()
                .with_title(title)
                .with_inner_size([900.0, 900.0])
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
        input::route_keys(&self.shared, ctx, raw);
    }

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
        let mut state = self.shared.lock();
        state.keyboard.sorted.remove(&ViewportId::ROOT);
        let visible = state.workspace.panel_visible;
        let chosen = gained_focus && !state.viewer_just_closed();
        drop(state);
        if visible {
            egui::CentralPanel::default().show(ui, |ui| self.panel.show(ui, &self.shared));
        } else if chosen {
            // On Wayland the hidden panel can still be chosen in the task switcher.
            self.shared.run(&ctx, Command::ShowPanel);
        }
    }

    fn clear_color(&self, _: &egui::Visuals) -> [f32; 4] {
        [0.0; 4]
    }
}
