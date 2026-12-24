//! The windows of the reader. The binary and the live check share this code.

mod app;
pub mod backend;
mod bench;
mod chat;
mod chat_pane;
mod fake;
pub mod fake_services;
pub mod fake_store;
mod input;
mod list;
mod notes;
mod overlay;
mod panel;
mod search;
mod sections;
pub mod state;
mod study;
mod tiles;
mod translation;
mod view;
mod viewer;
#[cfg(target_os = "linux")]
mod wayland_drop;
mod web;
#[cfg(test)]
mod windows_test;

use std::path::PathBuf;
use std::sync::Arc;

use eframe::egui::{self, Context, ViewportBuilder};
use reader_services::Services;
use reader_store::Store;

use crate::app::App;
use crate::backend::Backend;
pub use crate::bench::Bench;
use crate::state::Shared;
#[cfg(target_os = "linux")]
use crate::wayland_drop::WaylandDrops;

/// winit reports dropped files itself on other systems.
#[cfg(not(target_os = "linux"))]
struct WaylandDrops;

#[cfg(not(target_os = "linux"))]
impl WaylandDrops {
    fn listen(_: &eframe::CreationContext, _: &Arc<Shared>) -> Option<Self> {
        None
    }
}

/// Wayland takes the icon of a window from the desktop file with this name.
const APP_ID: &str = "landscape-pdf-reader";

/// winit prefers Wayland under the same condition.
fn is_wayland() -> bool {
    cfg!(target_os = "linux")
        && ["WAYLAND_DISPLAY", "WAYLAND_SOCKET"]
            .iter()
            .any(|name| std::env::var_os(name).is_some_and(|value| !value.is_empty()))
}

fn set_options(ctx: &eframe::egui::Context) {
    ctx.options_mut(|options| {
        options.zoom_with_keyboard = false;
        // egui would close the panel with Ctrl+Q, which only hides it.
        options.quit_shortcuts.clear();
    });
}

/// Runs the windows until the user quits and the store wrote everything. `started` runs before the first frame.
pub fn run(
    backend: Backend,
    store: Store,
    services: Services,
    file: Option<PathBuf>,
    settings: Option<PathBuf>,
    bench: Option<Bench>,
    started: impl FnOnce(&Context, &Arc<Shared>) + 'static,
) -> eframe::Result {
    let wayland = is_wayland();
    let shared = Arc::new(Shared::new(
        backend.sender,
        store.sender,
        services.sender,
        wayland,
    ));
    if let Some(settings) = settings {
        shared.lock().chat.keep_settings(settings);
    }
    let state = Arc::clone(&shared);
    // Made from `landscape-suave.svg`. The viewers inherit it.
    let icon = eframe::icon_data::from_png_bytes(include_bytes!("../icon.png"))
        .expect("the icon is a valid PNG");
    let options = eframe::NativeOptions {
        // The hidden panel is transparent on Wayland. See `Shared::show_panel`.
        viewport: ViewportBuilder::default()
            .with_title("Control Panel")
            .with_icon(icon)
            .with_inner_size([440.0, 900.0])
            .with_min_inner_size([320.0, 320.0])
            .with_transparent(wayland),
        ..Default::default()
    };
    let result = eframe::run_native(
        APP_ID,
        options,
        Box::new(move |cc| {
            // Ctrl with plus and minus zooms the page, not the interface.
            set_options(&cc.egui_ctx);
            cc.egui_ctx.set_theme(egui::Theme::Light);
            shared.listen(&cc.egui_ctx, backend.receiver);
            shared.listen_store(&cc.egui_ctx, store.receiver);
            shared.listen_services(&cc.egui_ctx, services.receiver);
            let viewer = shared.lock().workspace.target();
            if let Some(file) = file {
                shared.open(&cc.egui_ctx, viewer, file);
            }
            if let Some(bench) = bench {
                bench::start(bench, &shared, &cc.egui_ctx);
            }
            started(&cc.egui_ctx, &shared);
            let drops = WaylandDrops::listen(cc, &shared);
            Ok(Box::new(App::new(shared, drops)))
        }),
    );
    state.lock().close_store();
    let _ = store.thread.join();
    result
}
