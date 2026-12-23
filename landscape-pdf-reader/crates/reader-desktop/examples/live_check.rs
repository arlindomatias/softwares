//! Opens real windows for a few seconds and hides, restores and closes them.
//! Run it on Wayland as is, and on X11 with `env -u WAYLAND_DISPLAY`:
//! `cargo run -p reader-desktop --example live_check [file.pdf]`
//! With a file it uses the real worker, so build the workspace first.

use std::sync::Arc;
use std::thread::sleep;
use std::time::{Duration, Instant};

use eframe::egui::{Context, ViewportCommand, ViewportId};
use reader_core::ViewerId;
use reader_core::workspace::{Command, DocumentState};

use reader_desktop::backend::{start_fake, start_worker};
use reader_desktop::state::{Shared, viewport_id};

const LIMIT: Duration = Duration::from_secs(5);

fn wait(what: &str, done: impl Fn() -> bool) {
    let start = Instant::now();
    while !done() {
        if start.elapsed() > LIMIT {
            eprintln!("FAILED: {what}");
            std::process::exit(1);
        }
        sleep(Duration::from_millis(5));
    }
    eprintln!("ok: {what} ({} ms)", start.elapsed().as_millis());
}

/// Scrolls for a while and returns the frames drawn per second.
fn scroll(ctx: &Context, shared: &Shared, viewer: ViewerId) -> f64 {
    let passes = || ctx.cumulative_pass_nr_for(viewport_id(viewer));
    let (start, first) = (Instant::now(), passes());
    while start.elapsed() < Duration::from_secs(2) {
        let (dx, dy) = (0.0, 4.0);
        shared.run(ctx, Command::ScrollBy { viewer, dx, dy });
        sleep(Duration::from_millis(8));
    }
    (passes() - first) as f64 / start.elapsed().as_secs_f64()
}

fn drive(ctx: &Context, shared: &Arc<Shared>) {
    let (ctx, shared) = (ctx.clone(), Arc::clone(shared));
    std::thread::spawn(move || {
        let close = |id| ctx.send_viewport_cmd_to(id, ViewportCommand::Close);
        let panel_visible = || shared.lock().workspace.panel_visible;
        let window = |viewer| {
            ctx.input_for(ViewportId::ROOT, |i| {
                i.raw.viewports.contains_key(&viewport_id(viewer))
            })
        };
        let viewer = shared.lock().workspace.target().unwrap();
        wait("the document opens", || {
            let state = shared.lock();
            let view = state.workspace.view(viewer);
            view.is_some_and(|(_, d)| matches!(d.state, DocumentState::Ready(_)))
        });
        sleep(Duration::from_secs(1));
        eprintln!(
            "scrolling, panel shown: {:.0} fps",
            scroll(&ctx, &shared, viewer)
        );

        close(ViewportId::ROOT);
        wait("closing the panel hides it", || !panel_visible());
        let fps = scroll(&ctx, &shared, viewer);
        eprintln!("scrolling, panel hidden: {fps:.0} fps");
        assert_fps(fps);

        shared.run(&ctx, Command::OpenViewer);
        let second = shared.lock().workspace.target().unwrap();
        wait("a viewer opens while the panel is hidden", || {
            ctx.cumulative_pass_nr_for(viewport_id(second)) > 2
        });
        sleep(Duration::from_secs(1));
        close(viewport_id(second));
        wait("a viewer closes while the panel is hidden", || {
            !shared.lock().workspace.viewers.contains_key(&second)
        });
        ctx.request_repaint_of(ViewportId::ROOT);
        wait("its window is removed", || {
            ctx.request_repaint_of(ViewportId::ROOT);
            !window(second)
        });

        shared.run(&ctx, Command::ShowPanel);
        let passes = ctx.cumulative_pass_nr_for(ViewportId::ROOT);
        wait("the panel returns", || {
            ctx.cumulative_pass_nr_for(ViewportId::ROOT) > passes && panel_visible()
        });
        sleep(Duration::from_secs(2));

        close(ViewportId::ROOT);
        wait("the panel hides again", || !panel_visible());
        close(viewport_id(viewer));
        wait("closing the last viewer restores the panel", panel_visible);
        sleep(Duration::from_secs(1));
        close(ViewportId::ROOT);
    });
}

fn assert_fps(fps: f64) {
    if fps < 30.0 {
        eprintln!("FAILED: the viewer stalls");
        std::process::exit(1);
    }
}

fn main() -> eframe::Result {
    if let Some(file) = std::env::args_os().nth(1) {
        let executable = std::env::current_exe().expect("the executable has a path");
        let target = executable.ancestors().nth(2).expect("it is in examples/");
        let backend = start_worker(target).expect("the worker starts");
        return reader_desktop::run(backend, Some(file.into()), false, drive);
    }
    let file = std::env::temp_dir().join("reader-desktop-live.pdf");
    std::fs::write(&file, "").expect("the temporary folder is writable");
    let result = reader_desktop::run(start_fake(), Some(file.clone()), false, drive);
    let _ = std::fs::remove_file(file);
    result
}
