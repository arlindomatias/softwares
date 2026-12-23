//! The benchmarks started with `READER_BENCH`. They end the process.
//!
//! No hook runs after a frame is presented. The next pass starts after that, so
//! its start counts as the end of the frame before. This never reports too little.

use std::collections::VecDeque;
use std::fmt::Display;
use std::io::Write;
use std::sync::Arc;
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread;
use std::time::{Duration, Instant};

use eframe::egui::{Context, Event, Modifiers, PointerButton, Pos2, RawInput, Rect, ViewportId};
use reader_core::layout::Anchor;
use reader_core::selection::Selection;
use reader_core::workspace::{Command, DocumentState, Tool, Zoom};
use reader_core::{Destination, SubtabId, ViewerId};

use crate::input::{Action, act};
use crate::state::{Shared, Side, viewport_id};

const SWITCHES: u32 = 30;
const FRAMES: usize = 330;
const SELECTIONS: usize = 30;
/// Pages searched for enough text to select.
const TEXT_PAGES: u32 = 20;
/// Logical pixels scrolled in each frame, and in one direction.
const STEP: f64 = 8.0;
const DISTANCE: f64 = 1200.0;
const LIMIT: Duration = Duration::from_secs(30);

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Bench {
    /// Time to the first page with every visible tile.
    FirstPage,
    /// Subtab switches, scrolling and selection. See `agent-tasks.md`.
    Interaction,
}

/// What a frame of the measured viewer showed.
#[derive(Clone, Copy, Debug, PartialEq)]
struct Frame {
    subtab: Option<SubtabId>,
    anchor: Option<Anchor>,
    /// Every visible tile was drawn.
    complete: bool,
}

/// The start of a pass, and the frame presented before it.
struct Sample {
    start: Instant,
    before: Frame,
}

/// Observes the passes of one viewer, and the excerpt in the panel.
pub struct Probe {
    viewer: ViewerId,
    /// Pointer events for the viewer, one for each pass.
    input: VecDeque<Event>,
    /// When the viewer got the last release of the mouse.
    released: Sender<Instant>,
    /// The excerpt in the last frame of the panel, once it is presented.
    excerpts: Sender<(Instant, Selection)>,
    excerpt: Option<Selection>,
    /// The last frame of the panel had a new excerpt.
    fresh: bool,
    samples: Sender<Sample>,
    last: Option<Frame>,
    /// Logical pixels per frame. Zero does not scroll.
    scroll: f64,
    travelled: f64,
    /// The code to exit with at the next pass.
    exit: Option<i32>,
}

pub fn start(bench: Bench, shared: &Arc<Shared>, ctx: &Context) {
    let mut state = shared.lock();
    let Some(viewer) = state.workspace.target() else {
        return;
    };
    let (samples, receiver) = channel();
    let (released, releases) = channel();
    let (excerpts, excerpt_receiver) = channel();
    state.probe = Some(Probe {
        viewer,
        input: VecDeque::new(),
        released,
        excerpts,
        excerpt: None,
        fresh: false,
        samples,
        last: None,
        scroll: 0.0,
        travelled: 0.0,
        exit: None,
    });
    drop(state);
    let run = Run {
        shared: Arc::clone(shared),
        ctx: ctx.clone(),
        viewer,
        samples: receiver,
        releases,
        excerpts: excerpt_receiver,
    };
    thread::spawn(move || {
        let result = match bench {
            Bench::FirstPage => run.first_page(),
            Bench::Interaction => run.interaction(),
        };
        let code = i32::from(result.is_err());
        if let Err(error) = result {
            eprintln!("The benchmark failed: {error}");
        }
        // Exiting on this thread would crash the one that draws.
        if let Some(probe) = run.shared.lock().probe.as_mut() {
            probe.exit = Some(code);
        }
        run.ctx.request_repaint_of(viewport_id(viewer));
        thread::sleep(Duration::from_secs(5));
        std::process::exit(code);
    });
}

/// Adds the next pointer event to the input that a window got from the system.
pub fn send_input(shared: &Shared, ctx: &Context, raw: &mut RawInput) {
    let mut state = shared.lock();
    let Some(probe) = state.probe.as_mut() else {
        return;
    };
    if raw.viewport_id != viewport_id(probe.viewer) {
        return;
    }
    let Some(event) = probe.input.pop_front() else {
        return;
    };
    if matches!(event, Event::PointerButton { pressed: false, .. }) {
        let _ = probe.released.send(Instant::now());
    }
    raw.events.push(event);
    ctx.request_repaint_of(raw.viewport_id);
}

/// Runs at the start of every pass of the panel.
pub fn panel_started(shared: &Shared) {
    let start = Instant::now();
    if let Some(probe) = shared.lock().probe.as_mut()
        && std::mem::take(&mut probe.fresh)
        && let Some(excerpt) = probe.excerpt
    {
        let _ = probe.excerpts.send((start, excerpt));
    }
}

/// Runs at the end of every pass of the panel. A new excerpt asks for the next
/// pass, which reports it.
pub fn panel_ended(shared: &Shared, ctx: &Context) {
    let mut state = shared.lock();
    let excerpt = state.excerpt.as_ref().filter(|e| e.complete);
    let excerpt = excerpt.map(|e| e.selection);
    let Some(probe) = state.probe.as_mut() else {
        return;
    };
    if std::mem::replace(&mut probe.excerpt, excerpt) != excerpt && excerpt.is_some() {
        probe.fresh = true;
        ctx.request_repaint_of(ViewportId::ROOT);
    }
}

/// Runs at the start of every pass of a viewer.
pub fn pass_started(shared: &Arc<Shared>, ctx: &Context, viewer: ViewerId) {
    let start = Instant::now();
    let mut state = shared.lock();
    let Some(probe) = state.probe.as_mut().filter(|probe| probe.viewer == viewer) else {
        return;
    };
    if let Some(code) = probe.exit {
        std::process::exit(code);
    }
    if let Some(before) = probe.last {
        let _ = probe.samples.send(Sample { start, before });
    }
    if probe.scroll == 0.0 {
        return;
    }
    let step = probe.scroll;
    probe.travelled += step;
    let turn = probe.travelled >= DISTANCE || probe.travelled <= 0.0;
    let stuck = state
        .view(viewer)
        .is_none_or(|view| view.scroll_by(0.0, step).is_none());
    if let Some(probe) = state.probe.as_mut().filter(|_| turn || stuck) {
        probe.scroll = -step;
    }
    drop(state);
    act(
        shared,
        ctx,
        Side::Viewer,
        Some(viewer),
        Action::Scroll(0.0, step),
    );
}

/// Runs at the end of every pass of a viewer. Asks for the next pass until
/// this frame was reported.
pub fn pass_ended(shared: &Shared, ctx: &Context, viewer: ViewerId, complete: bool) {
    let mut state = shared.lock();
    let shown = state.workspace.viewers.get(&viewer).and_then(|v| v.subtab);
    let anchor = state
        .workspace
        .view(viewer)
        .map(|(subtab, _)| subtab.anchor);
    let Some(probe) = state.probe.as_mut().filter(|probe| probe.viewer == viewer) else {
        return;
    };
    let frame = Frame {
        subtab: shown,
        anchor,
        complete,
    };
    if probe.last.replace(frame) != Some(frame) || probe.scroll != 0.0 {
        ctx.request_repaint();
    }
}

struct Run {
    shared: Arc<Shared>,
    ctx: Context,
    viewer: ViewerId,
    samples: Receiver<Sample>,
    releases: Receiver<Instant>,
    excerpts: Receiver<(Instant, Selection)>,
}

impl Run {
    fn first_page(&self) -> Result<(), String> {
        self.wait(|frame| frame.complete)?;
        report("first_page", None)
    }

    fn interaction(&self) -> Result<(), String> {
        let viewer = self.viewer;
        self.wait(|frame| frame.complete)?;
        let state = self.shared.lock();
        let (pages, first) = (
            state.workspace.view(viewer).map(|(_, d)| d.pages.len()),
            state.workspace.viewers.get(&viewer).and_then(|v| v.subtab),
        );
        drop(state);
        let (Some(pages), Some(first)) = (pages, first) else {
            return Err("no document is shown".into());
        };
        let place = |page| Destination { page, top: None };
        self.run(Command::NewSubtab {
            viewer,
            from: first,
            destination: Some(place(pages as u32 / 2)),
            name: None,
        });
        self.wait(|frame| frame.complete && frame.subtab != Some(first))?;
        let state = self.shared.lock();
        let second = state.workspace.viewers.get(&viewer).and_then(|v| v.subtab);
        drop(state);
        let second = second.ok_or("the second subtab is missing")?;

        for trial in 0..SWITCHES {
            // Pauses of different lengths meet the display at different moments.
            thread::sleep(Duration::from_millis(100 + u64::from(trial * 7 % 17)));
            self.samples.try_iter().for_each(drop);
            let subtab = if trial % 2 == 0 { first } else { second };
            let issued = Instant::now();
            self.run(Command::ShowSubtab { viewer, subtab });
            let shown = self.wait(|frame| frame.complete && frame.subtab == Some(subtab))?;
            report("subtab_switch", Some(shown.duration_since(issued)))?;
        }

        self.scroll(first)?;
        self.select()?;
        report("done", None)
    }

    fn scroll(&self, subtab: SubtabId) -> Result<(), String> {
        let viewer = self.viewer;
        self.run(Command::ShowSubtab { viewer, subtab });
        let fits = |shared: &Shared| {
            let state = shared.lock();
            let view = state.view(viewer);
            view.is_some_and(|view| view.at_edge(true) && view.at_edge(false))
        };
        if fits(&self.shared) {
            let zoom = Zoom::Factor(2.0);
            self.run(Command::SetZoom { viewer, zoom });
        }
        if fits(&self.shared) {
            return Err("the document is too short to scroll".into());
        }
        // Caches every page of the path and one more viewer height.
        let mut distance = 0.0;
        let height = f64::from(self.shared.lock().screen(viewer).size.y);
        self.wait(|frame| frame.complete)?;
        while distance < DISTANCE + height {
            let step = height / 2.0;
            distance += step;
            let before = self.anchor();
            let action = Action::Scroll(0.0, step);
            act(&self.shared, &self.ctx, Side::Viewer, Some(viewer), action);
            let after = self.anchor();
            if before == after {
                break;
            }
            self.wait(|frame| frame.complete && frame.anchor == after)?;
        }
        self.run(Command::GoTo {
            viewer,
            destination: Destination { page: 0, top: None },
        });
        let start = self.anchor();
        self.wait(|frame| frame.complete && frame.anchor == start)?;

        if let Some(probe) = self.shared.lock().probe.as_mut() {
            (probe.scroll, probe.travelled) = (STEP, 0.0);
        }
        self.ctx.request_repaint_of(viewport_id(viewer));
        let (mut previous, mut incomplete) = (None, 0);
        let mut frames = 0;
        while frames < FRAMES {
            let sample = self.sample(Instant::now() + LIMIT)?;
            // The first interval also holds the idle time before scrolling.
            if sample.before.anchor == start && frames == 0 {
                previous = None;
            }
            if let Some(previous) = previous.replace(sample.start) {
                incomplete += usize::from(!sample.before.complete);
                report("frame", Some(sample.start.duration_since(previous)))?;
                frames += 1;
            }
        }
        if incomplete > 0 {
            return Err(format!("{incomplete} frames were not cached"));
        }
        Ok(())
    }

    /// Drags over text of the viewer, through the same path as real input.
    fn select(&self) -> Result<(), String> {
        let viewer = self.viewer;
        if let Some(probe) = self.shared.lock().probe.as_mut() {
            probe.scroll = 0.0;
        }
        let tool = Tool::SelectText;
        self.run(Command::SetTool { viewer, tool });
        let letters = self.letters()?;
        let half = letters.len() / 2;
        for trial in 0..SELECTIONS {
            thread::sleep(Duration::from_millis(100 + trial as u64 * 7 % 17));
            // The prime steps give each trial its own start and end.
            let start = letters[trial * 7 % half];
            let end = letters[half + trial * 11 % half];
            let button = |pos, pressed| Event::PointerButton {
                pos,
                button: PointerButton::Primary,
                pressed,
                modifiers: Modifiers::NONE,
            };
            self.excerpts.try_iter().for_each(drop);
            self.releases.try_iter().for_each(drop);
            if let Some(probe) = self.shared.lock().probe.as_mut() {
                probe.input = VecDeque::from([
                    Event::PointerMoved(start),
                    button(start, true),
                    Event::PointerMoved(start + (end - start) / 2.0),
                    Event::PointerMoved(end),
                    button(end, false),
                ]);
            }
            self.ctx.request_repaint_of(viewport_id(viewer));
            let released = self.releases.recv_timeout(LIMIT);
            let released = released.map_err(|_| "the viewer got no input")?;
            let shown = self.excerpts.recv_timeout(LIMIT);
            let (shown, _) = shown.map_err(|_| "the panel shows no new excerpt")?;
            let Some(time) = shown.checked_duration_since(released) else {
                return Err("the excerpt changed before the mouse was released".into());
            };
            report("selection", Some(time))?;
        }
        Ok(())
    }

    /// Where the letters in the window are, on the first page that has enough.
    fn letters(&self) -> Result<Vec<Pos2>, String> {
        let viewer = self.viewer;
        for page in 0..TEXT_PAGES {
            self.run(Command::GoTo {
                viewer,
                destination: Destination { page, top: None },
            });
            let limit = Instant::now() + LIMIT;
            loop {
                let state = self.shared.lock();
                let (Some((subtab, document)), Some(view)) =
                    (state.workspace.view(viewer), state.view(viewer))
                else {
                    return Err("no document is shown".into());
                };
                let Some(size) = document.pages.get(page as usize) else {
                    return Err("the document has too little text to select".into());
                };
                if let Some(glyphs) = state.text(viewer, page) {
                    let window = Rect::from_min_size(Pos2::ZERO, state.screen(viewer).size);
                    let visible = glyphs.iter().filter(|glyph| glyph.char != ' ');
                    let rects = visible.filter_map(|glyph| glyph.rect).map(|rect| {
                        let rect = subtab.layout.rotation().rect(rect, *size);
                        view.part_rect(page, rect).center()
                    });
                    let letters: Vec<_> = rects.filter(|p| window.contains(*p)).collect();
                    if letters.len() >= 200 {
                        return Ok(letters);
                    }
                    break;
                }
                drop(state);
                if Instant::now() > limit {
                    return Err("the text of a page did not arrive".into());
                }
                thread::sleep(Duration::from_millis(20));
            }
        }
        Err("the document has too little text to select".into())
    }

    fn run(&self, command: Command) {
        self.shared.run(&self.ctx, command);
    }

    fn anchor(&self) -> Option<Anchor> {
        let state = self.shared.lock();
        state.workspace.view(self.viewer).map(|(s, _)| s.anchor)
    }

    /// The moment a frame that matches had been presented.
    fn wait(&self, done: impl Fn(&Frame) -> bool) -> Result<Instant, String> {
        let limit = Instant::now() + LIMIT;
        loop {
            let sample = self.sample(limit)?;
            if done(&sample.before) {
                return Ok(sample.start);
            }
        }
    }

    fn sample(&self, limit: Instant) -> Result<Sample, String> {
        loop {
            let state = self.shared.lock();
            let view = state.workspace.view(self.viewer);
            let failed = view.is_some_and(|(_, d)| matches!(d.state, DocumentState::Failed(_)));
            if let Some(error) = &state.error {
                return Err(error.clone());
            }
            if failed {
                return Err("the document could not be opened".into());
            }
            drop(state);
            if let Ok(sample) = self.samples.recv_timeout(Duration::from_millis(100)) {
                return Ok(sample);
            }
            if Instant::now() > limit {
                return Err("timeout".into());
            }
        }
    }
}

fn report(event: impl Display, time: Option<Duration>) -> Result<(), String> {
    let ms = time.map_or_else(String::new, |time| {
        format!(",\"ms\":{:.3}", time.as_secs_f64() * 1000.0)
    });
    let mut out = std::io::stdout().lock();
    writeln!(out, "{{\"event\":\"{event}\"{ms}}}")
        .and_then(|()| out.flush())
        .map_err(|error| error.to_string())
}
