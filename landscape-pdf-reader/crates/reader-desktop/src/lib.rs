//! The windows of the reader. The binary and the live check share this code.

mod app;
pub mod backend;
mod bench;
mod chat;
mod chat_pane;
mod fake;
pub mod fake_services;
pub mod fake_store;
pub mod handover;
mod input;
mod list;
mod look;
mod notes;
mod overlay;
mod panel;
mod properties;
mod search;
mod sections;
mod settings;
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
use eframe::egui_wgpu::{WgpuConfiguration, WgpuSetup};
use eframe::wgpu::Backends;
use reader_services::Services;
use reader_store::Store;

use crate::app::App;
use crate::backend::Backend;
pub use crate::bench::Bench;
use crate::handover::First;
use crate::state::{Shared, window_size};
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

    fn raiser(&self) -> Box<dyn Fn(String) + Send> {
        Box::new(|_| {})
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
    look::apply(ctx);
}

/// Some Intel drivers for Windows crash in Vulkan, which ends the reader without a
/// message. `WGPU_BACKEND` still chooses any backend.
fn wgpu_options() -> WgpuConfiguration {
    let mut options = WgpuConfiguration::default();
    if cfg!(windows)
        && Backends::from_env().is_none()
        && let WgpuSetup::CreateNew(setup) = &mut options.wgpu_setup
    {
        setup.instance_descriptor.backends = Backends::DX12 | Backends::GL;
    }
    options
}

/// Files that the reader keeps.
pub struct Files {
    pub notes: PathBuf,
    pub settings: PathBuf,
    pub chat_settings: PathBuf,
    /// The open documents. A second reader starts empty and leaves the session of
    /// the first alone.
    pub first: Option<First>,
}

/// Runs the windows until the user quits and the store wrote everything. `started` runs before the first frame.
pub fn run(
    backend: Backend,
    store: Store,
    services: Services,
    file: Option<PathBuf>,
    files: Option<Files>,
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
    let (mut session, mut listener) = (None, None);
    if let Some(files) = files {
        let mut state = shared.lock();
        state.keep_settings(files.settings);
        state.chat.keep_settings(files.chat_settings);
        drop(state);
        if let Some(first) = files.first {
            session = Some(Arc::new(first.session));
            listener = first.listener;
        }
    }
    let last = session.as_ref().map(|file| file.load());
    let panel_size = last.as_ref().and_then(|last| window_size(last.panel?));
    let kept = session.clone();
    let state = Arc::clone(&shared);
    // Made from `landscape.svg`. The viewers inherit it.
    let icon = eframe::icon_data::from_png_bytes(include_bytes!("../icon.png"))
        .expect("the icon is a valid PNG");
    let options = eframe::NativeOptions {
        // The hidden panel is transparent on Wayland. See `Shared::show_panel`.
        viewport: ViewportBuilder::default()
            .with_title("Control Panel")
            .with_icon(icon)
            .with_inner_size(panel_size.unwrap_or(egui::vec2(440.0, 900.0)))
            .with_min_inner_size([368.0, 320.0])
            .with_transparent(wayland),
        wgpu_options: wgpu_options(),
        ..Default::default()
    };
    let result = eframe::run_native(
        APP_ID,
        options,
        Box::new(move |cc| {
            // Ctrl with plus and minus zooms the page, not the interface.
            set_options(&cc.egui_ctx);
            cc.egui_ctx.set_theme(egui::Theme::Light);
            shared.listen(&cc.egui_ctx, backend.receiver, backend.restart);
            shared.listen_store(&cc.egui_ctx, store.receiver);
            shared.listen_services(&cc.egui_ctx, services.receiver);
            if let Some(last) = last {
                shared.update(&cc.egui_ctx, |state| state.restore(last));
            }
            if let Some(file) = &session {
                shared.keep_session(file);
            }
            let viewer = shared.lock().workspace.target();
            if let Some(file) = file {
                shared.open(&cc.egui_ctx, viewer, file);
            }
            if let Some(bench) = bench {
                bench::start(bench, &shared, &cc.egui_ctx);
            }
            started(&cc.egui_ctx, &shared);
            let drops = WaylandDrops::listen(cc, &shared);
            if let Some(drops) = &drops {
                shared.lock().raise_panel = Some(drops.raiser());
            }
            if let Some(listener) = listener {
                handover::serve(listener, &shared, &cc.egui_ctx);
            }
            Ok(Box::new(App::new(shared, drops)))
        }),
    );
    state.lock().quitting = true;
    // Without windows nothing was restored, and an empty session must not replace it.
    if let (Some(file), Ok(())) = (kept, &result) {
        state.save_session(&file);
    }
    state.lock().close_store();
    let _ = store.thread.join();
    result
}
