//! Opens real windows for a few seconds. It moves subtabs between them, then hides,
//! restores and closes them.
//! Build the workspace first, then run it off screen:
//! `python3 bench/off_screen.py [--wayland] -- target/debug/examples/live_check [file.pdf]`
//! With a file it uses the real worker. `LIVE_CHECK_FPS` changes the lowest
//! accepted frame rate, because software rendering on X11 is slow.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread::sleep;
use std::time::{Duration, Instant};

use eframe::egui::{Context, ViewportCommand, ViewportId};
use reader_core::ViewerId;
use reader_core::workspace::{Command, DocumentState};

use reader_desktop::backend::{start_fake, start_worker};
use reader_desktop::state::{Shared, viewport_id};
use reader_desktop::{fake_services, fake_store};

const LIMIT: Duration = Duration::from_secs(5);
static PASSED: AtomicBool = AtomicBool::new(false);

fn wait(what: &str, done: impl Fn() -> bool) -> Result<(), String> {
    let start = Instant::now();
    while !done() {
        if start.elapsed() > LIMIT {
            return Err(what.into());
        }
        sleep(Duration::from_millis(5));
    }
    eprintln!("ok: {what} ({} ms)", start.elapsed().as_millis());
    Ok(())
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
    std::thread::spawn(move || match check(&ctx, &shared) {
        Ok(()) => PASSED.store(true, Ordering::Relaxed),
        Err(what) => {
            eprintln!("FAILED: {what}");
            shared.run(&ctx, Command::Quit);
        }
    });
}

fn check(ctx: &Context, shared: &Shared) -> Result<(), String> {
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
        view.is_some_and(|(_, d)| matches!(d.state, DocumentState::Ready))
    })?;
    sleep(Duration::from_secs(1));
    eprintln!(
        "scrolling, panel shown: {:.0} fps",
        scroll(ctx, shared, viewer)
    );

    let subtab = |viewer| shared.lock().workspace.viewers.get(&viewer)?.subtab;
    let passes = |viewer| ctx.cumulative_pass_nr_for(viewport_id(viewer));
    let reading = subtab(viewer).ok_or("the viewer is empty")?;
    shared.run(
        ctx,
        Command::NewSubtab {
            viewer,
            from: reading,
            destination: None,
            name: Some("Figure 4".into()),
        },
    );
    let figure = subtab(viewer).ok_or("the new subtab is not shown")?;
    shared.run(ctx, Command::MoveToNewViewer(figure));
    let beside = shared.lock().workspace.target().ok_or("no target")?;
    wait("a subtab moves to a new viewer", || {
        subtab(viewer) == Some(reading) && subtab(beside) == Some(figure) && passes(beside) > 2
    })?;
    let anchor = |viewer| {
        let state = shared.lock();
        state
            .workspace
            .view(viewer)
            .map(|(subtab, _)| subtab.anchor)
    };
    let before = anchor(viewer);
    let fps = scroll(ctx, shared, beside);
    eprintln!("scrolling the second viewer: {fps:.0} fps");
    if anchor(viewer) != before || anchor(beside) == before {
        return Err("the viewers are not independent".into());
    }

    close(ViewportId::ROOT);
    wait("closing the panel hides it", || !panel_visible())?;
    // Off screen on X11 it covers the first viewer, which then draws nothing.
    let fps = scroll(ctx, shared, beside);
    eprintln!("scrolling, panel hidden: {fps:.0} fps");
    check_fps(fps)?;

    shared.run(ctx, Command::CloseSubtab(figure));
    wait("a subtab closes while the panel is hidden", || {
        !shared.lock().workspace.subtabs.contains_key(&figure)
    })?;
    close(viewport_id(beside));
    wait("the second viewer closes", || {
        ctx.request_repaint_of(ViewportId::ROOT);
        !shared.lock().workspace.viewers.contains_key(&beside) && !window(beside)
    })?;

    shared.run(ctx, Command::OpenViewer);
    let second = shared.lock().workspace.target().unwrap();
    wait("a viewer opens while the panel is hidden", || {
        ctx.cumulative_pass_nr_for(viewport_id(second)) > 2
    })?;
    sleep(Duration::from_secs(1));
    close(viewport_id(second));
    wait("a viewer closes while the panel is hidden", || {
        !shared.lock().workspace.viewers.contains_key(&second)
    })?;
    ctx.request_repaint_of(ViewportId::ROOT);
    wait("its window is removed", || {
        ctx.request_repaint_of(ViewportId::ROOT);
        !window(second)
    })?;

    shared.run(ctx, Command::ShowPanel);
    let passes = ctx.cumulative_pass_nr_for(ViewportId::ROOT);
    wait("the panel returns", || {
        ctx.cumulative_pass_nr_for(ViewportId::ROOT) > passes && panel_visible()
    })?;
    sleep(Duration::from_secs(2));

    close(ViewportId::ROOT);
    wait("the panel hides again", || !panel_visible())?;
    close(viewport_id(viewer));
    wait("closing the last viewer restores the panel", panel_visible)?;
    sleep(Duration::from_secs(1));
    close(ViewportId::ROOT);
    Ok(())
}

fn check_fps(fps: f64) -> Result<(), String> {
    let limit = std::env::var("LIVE_CHECK_FPS").map_or(Ok(30.0), |value| value.parse::<f64>());
    match limit {
        Ok(limit) if fps >= limit => Ok(()),
        Ok(limit) => Err(format!("{fps:.0} fps is below {limit}")),
        Err(error) => Err(format!("LIVE_CHECK_FPS: {error}")),
    }
}

fn main() -> std::process::ExitCode {
    let result = run();
    if let Err(error) = &result {
        eprintln!("{error}");
    }
    if result.is_ok() && PASSED.load(Ordering::Relaxed) {
        std::process::ExitCode::SUCCESS
    } else {
        std::process::ExitCode::FAILURE
    }
}

fn run() -> eframe::Result {
    let store = fake_store::start().0;
    let services = fake_services::start().0;
    if let Some(file) = std::env::args_os().nth(1) {
        let executable = std::env::current_exe().expect("the executable has a path");
        let target = executable.ancestors().nth(2).expect("it is in examples/");
        let backend = start_worker(target).expect("the worker starts");
        return reader_desktop::run(
            backend,
            store,
            services,
            Some(file.into()),
            None,
            None,
            drive,
        );
    }
    let file = std::env::temp_dir().join("reader-desktop-live.pdf");
    std::fs::write(&file, "").expect("the temporary folder is writable");
    let result = reader_desktop::run(
        start_fake(),
        store,
        services,
        Some(file.clone()),
        None,
        None,
        drive,
    );
    let _ = std::fs::remove_file(file);
    result
}
