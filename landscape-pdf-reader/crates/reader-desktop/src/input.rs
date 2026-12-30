//! Actions of the reader, the keys that start them and the commands they cause.

use std::sync::Arc;

use eframe::egui::{
    Context, Event, Id, InputOptions, Key, KeyboardShortcut, Modifiers, MouseWheelUnit, Popup,
    Pos2, RawInput, ViewportCommand, ViewportId,
};
use reader_core::layout::Anchor;
use reader_core::workspace::{Command, MAX_ZOOM, MIN_ZOOM, Tool, Zoom};
use reader_core::{Destination, SubtabId, ViewerId};

use crate::state::{Field, Shared, Side, State, viewport_id};
use crate::view::View;

pub const ZOOM_STEP: f64 = 1.25;
const ARROW_STEP: f64 = 40.0;
/// Part of the viewer height that Page Up and Page Down move.
const PAGE_STEP: f64 = 0.9;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Action {
    /// Logical pixels, positive to the right and down.
    Scroll(f64, f64),
    /// Up or down arrow. Shift makes it fast.
    Line {
        forward: bool,
        fast: bool,
    },
    /// Page Down or Page Up.
    Step {
        forward: bool,
    },
    /// Right or left arrow. A page wider than the viewer moves sideways first.
    Side {
        forward: bool,
    },
    /// The next or previous row in the modes that show one row.
    Turn {
        forward: bool,
    },
    Start,
    End,
    /// Zooms by a factor. With a position, the point below it stays in place.
    ZoomBy(f64, Option<Pos2>),
    Zoom(Zoom),
    Rotate,
    /// Between day and night.
    SwitchNight,
    /// Between Hand and Select Text.
    SwitchTool,
    Back,
    Forward,
    SwitchSubtab {
        forward: bool,
    },
    NewSubtab,
    CloseSubtab,
    StepMatch {
        forward: bool,
    },
    Copy,
    Undo,
    Redo,
    Find,
    Open,
    SwitchWindow,
    /// Hides the Control Panel or shows it again.
    TogglePanel,
    /// Shows the viewer in full screen or leaves it.
    FullScreen,
    Quit,
}

const NONE: Modifiers = Modifiers::NONE;
const CTRL: Modifiers = Modifiers::CTRL;
const CTRL_SHIFT: Modifiers = Modifiers::CTRL.plus(Modifiers::SHIFT);

/// Shortcuts of both windows. Menus and tooltips show the first of an action.
const SHORTCUTS: [(Modifiers, Key, Action); 37] = [
    (NONE, Key::F11, Action::FullScreen),
    (CTRL, Key::H, Action::TogglePanel),
    (CTRL, Key::O, Action::Open),
    (CTRL, Key::F, Action::Find),
    (NONE, Key::F6, Action::SwitchWindow),
    (CTRL, Key::Q, Action::Quit),
    (CTRL, Key::Z, Action::Undo),
    (CTRL_SHIFT, Key::Z, Action::Redo),
    (CTRL, Key::Y, Action::Redo),
    (CTRL, Key::T, Action::NewSubtab),
    (CTRL, Key::W, Action::CloseSubtab),
    (CTRL, Key::Tab, Action::SwitchSubtab { forward: true }),
    (
        CTRL_SHIFT,
        Key::Tab,
        Action::SwitchSubtab { forward: false },
    ),
    (CTRL, Key::PageDown, Action::SwitchSubtab { forward: true }),
    (CTRL, Key::PageUp, Action::SwitchSubtab { forward: false }),
    (Modifiers::ALT, Key::ArrowLeft, Action::Back),
    (Modifiers::ALT, Key::ArrowRight, Action::Forward),
    (NONE, Key::F3, Action::StepMatch { forward: true }),
    (
        Modifiers::SHIFT,
        Key::F3,
        Action::StepMatch { forward: false },
    ),
    (CTRL, Key::R, Action::Rotate),
    (CTRL, Key::I, Action::SwitchNight),
    (CTRL, Key::M, Action::SwitchTool),
    (CTRL, Key::Num0, Action::Zoom(Zoom::FitPage)),
    (CTRL, Key::Num1, Action::Zoom(Zoom::Factor(1.0))),
    (CTRL, Key::Num2, Action::Zoom(Zoom::FitWidth)),
    (CTRL, Key::Plus, Action::ZoomBy(ZOOM_STEP, None)),
    (CTRL, Key::Equals, Action::ZoomBy(ZOOM_STEP, None)),
    (CTRL_SHIFT, Key::Plus, Action::ZoomBy(ZOOM_STEP, None)),
    (CTRL_SHIFT, Key::Equals, Action::ZoomBy(ZOOM_STEP, None)),
    (CTRL, Key::Minus, Action::ZoomBy(1.0 / ZOOM_STEP, None)),
    (NONE, Key::Plus, Action::ZoomBy(ZOOM_STEP, None)),
    (NONE, Key::Equals, Action::ZoomBy(ZOOM_STEP, None)),
    // Plus needs Shift on most keyboards.
    (Modifiers::SHIFT, Key::Plus, Action::ZoomBy(ZOOM_STEP, None)),
    (
        Modifiers::SHIFT,
        Key::Equals,
        Action::ZoomBy(ZOOM_STEP, None),
    ),
    (NONE, Key::Minus, Action::ZoomBy(1.0 / ZOOM_STEP, None)),
    (CTRL, Key::Home, Action::Start),
    (CTRL, Key::End, Action::End),
];

/// The keys to show for an action.
pub fn keys(ctx: &Context, action: Action) -> String {
    let shortcut = SHORTCUTS.iter().find(|(_, _, a)| *a == action);
    shortcut.map_or_else(String::new, |(modifiers, key, _)| {
        ctx.format_shortcut(&KeyboardShortcut::new(*modifiers, *key))
    })
}

fn shortcut(key: Key, modifiers: Modifiers) -> Option<Action> {
    let matches = |(m, k, _): &&(Modifiers, Key, Action)| *k == key && modifiers.matches_exact(*m);
    SHORTCUTS.iter().find(matches).map(|(_, _, action)| *action)
}

/// Keys that move the page. The panel uses them for its own controls.
const MOVEMENT: [(Modifiers, Key, Action); 10] = [
    (NONE, Key::ArrowUp, line(false, false)),
    (NONE, Key::ArrowDown, line(true, false)),
    (Modifiers::SHIFT, Key::ArrowUp, line(false, true)),
    (Modifiers::SHIFT, Key::ArrowDown, line(true, true)),
    (NONE, Key::ArrowLeft, Action::Side { forward: false }),
    (NONE, Key::ArrowRight, Action::Side { forward: true }),
    (NONE, Key::PageUp, Action::Step { forward: false }),
    (NONE, Key::PageDown, Action::Step { forward: true }),
    (NONE, Key::Home, Action::Start),
    (NONE, Key::End, Action::End),
];

const fn line(forward: bool, fast: bool) -> Action {
    Action::Line { forward, fast }
}

fn movement(key: Key, modifiers: Modifiers) -> Option<Action> {
    let matches = |(m, k, _): &&(Modifiers, Key, Action)| *k == key && modifiers.matches_exact(*m);
    MOVEMENT.iter().find(matches).map(|(_, _, action)| *action)
}

/// What the pointer and other events do, for the list of shortcuts.
const OTHER_SHORTCUTS: [(&str, &str); 9] = [
    ("Copy the selected text", "Ctrl+C"),
    ("Drag the page while you select text", "Hold Space"),
    ("Follow a link, also to the web", "Ctrl and click"),
    ("Zoom at the pointer", "Ctrl and wheel"),
    ("Scroll", "Wheel"),
    ("Scroll faster", "Shift and wheel"),
    ("Scroll sideways", "Alt and wheel"),
    ("Leave full screen", "Escape"),
    ("Open the menu of a page or a tab", "Right click"),
];

/// The name of an action and all its keys, in the order of the tables.
pub fn all_shortcuts(ctx: &Context) -> Vec<(&'static str, String)> {
    let mut rows: Vec<(&'static str, String)> = Vec::new();
    for (modifiers, key, action) in SHORTCUTS.iter().chain(&MOVEMENT) {
        let keys = ctx.format_shortcut(&KeyboardShortcut::new(*modifiers, *key));
        let name = action.name();
        match rows.iter_mut().find(|(n, _)| *n == name) {
            Some((_, all)) => {
                all.push_str(", ");
                all.push_str(&keys);
            }
            None => rows.push((name, keys)),
        }
    }
    rows.extend(OTHER_SHORTCUTS.map(|(name, keys)| (name, keys.to_owned())));
    rows
}

impl Action {
    fn name(self) -> &'static str {
        match self {
            Self::Scroll(..) => "Scroll",
            Self::Line {
                forward: true,
                fast: false,
            } => "Scroll down",
            Self::Line {
                forward: false,
                fast: false,
            } => "Scroll up",
            Self::Line {
                forward: true,
                fast: true,
            } => "Scroll down fast",
            Self::Line {
                forward: false,
                fast: true,
            } => "Scroll up fast",
            Self::Step { forward: true } => "Next screen",
            Self::Step { forward: false } => "Previous screen",
            Self::Side { forward: true } | Self::Turn { forward: true } => "Next page",
            Self::Side { forward: false } | Self::Turn { forward: false } => "Previous page",
            Self::Start => "Start of the document",
            Self::End => "End of the document",
            Self::ZoomBy(factor, _) if factor < 1.0 => "Zoom out",
            Self::ZoomBy(..) => "Zoom in",
            Self::Zoom(Zoom::FitPage) => "Fit page",
            Self::Zoom(Zoom::FitWidth) => "Fit width",
            Self::Zoom(Zoom::Factor(_)) => "Zoom to 100%",
            Self::Rotate => "Rotate",
            Self::SwitchNight => "Switch between day and night",
            Self::SwitchTool => "Switch between Hand and Select Text",
            Self::Back => "Back",
            Self::Forward => "Forward",
            Self::SwitchSubtab { forward: true } => "Next subtab",
            Self::SwitchSubtab { forward: false } => "Previous subtab",
            Self::NewSubtab => "New subtab",
            Self::CloseSubtab => "Close subtab",
            Self::StepMatch { forward: true } => "Next match",
            Self::StepMatch { forward: false } => "Previous match",
            Self::Copy => "Copy the selected text",
            Self::Undo => "Undo",
            Self::Redo => "Redo",
            Self::Find => "Find",
            Self::Open => "Open a PDF",
            Self::SwitchWindow => "Switch between the windows",
            Self::TogglePanel => "Hide or show the Control Panel",
            Self::FullScreen => "Full screen of the page",
            Self::Quit => "Quit",
        }
    }
}

/// The actions of the keys pressed in this frame. A focused text field keeps
/// every key except those of the search, of the windows, of full screen and to quit.
pub fn key_actions(ctx: &Context, side: Side) -> Vec<Action> {
    let typing = ctx.text_edit_focused();
    let allowed = |action: &Action| {
        let kept = matches!(
            action,
            Action::Find
                | Action::SwitchWindow
                | Action::StepMatch { .. }
                | Action::FullScreen
                | Action::Quit
        );
        !typing || kept
    };
    ctx.input(|input| {
        let in_viewer = side == Side::Viewer;
        let action = |event: &Event| match event {
            Event::Key {
                key,
                pressed: true,
                modifiers,
                ..
            } => shortcut(*key, *modifiers)
                .or_else(|| movement(*key, *modifiers).filter(|_| in_viewer)),
            // egui reports Ctrl+C as this event. The panel copies its own text.
            Event::Copy => in_viewer.then_some(Action::Copy),
            _ => None,
        };
        let actions = input.events.iter().filter_map(action);
        actions.filter(allowed).collect()
    })
}

/// The window manager can change this too, so the window itself tells it.
pub fn is_full_screen(ctx: &Context, window: ViewportId) -> bool {
    ctx.input(|i| i.raw.viewports.get(&window)?.fullscreen) == Some(true)
}

/// Performs an action for a viewer. `side` is the window that asked for it.
pub fn act(
    shared: &Arc<Shared>,
    ctx: &Context,
    side: Side,
    viewer: Option<ViewerId>,
    action: Action,
) {
    match action {
        Action::Find => return shared.focus_panel(ctx, Some(Field::Find)),
        Action::Open => return shared.choose_file(ctx, viewer),
        Action::TogglePanel => {
            return shared.update(ctx, |state| {
                if !state.workspace.panel_visible {
                    state.apply(Command::ShowPanel)
                } else if state.workspace.viewers.is_empty() {
                    // Hiding the last window would quit.
                    Vec::new()
                } else {
                    state.apply(Command::ClosePanel)
                }
            });
        }
        Action::Quit => return shared.run(ctx, Command::Quit),
        Action::SwitchNight => {
            return shared.update(ctx, |state| {
                let night = state.workspace.night.switched();
                state.apply(Command::SetNightMode(night))
            });
        }
        Action::SwitchWindow if side == Side::Viewer => return shared.focus_panel(ctx, None),
        _ => {}
    }
    let Some(viewer) = viewer else {
        return;
    };
    match action {
        Action::SwitchWindow => return shared.focus_viewer(ctx, viewer),
        Action::FullScreen => {
            let window = viewport_id(viewer);
            let full = !is_full_screen(ctx, window);
            return ctx.send_viewport_cmd_to(window, ViewportCommand::Fullscreen(full));
        }
        Action::Copy => {
            let text = shared.lock().selected_text(viewer);
            if !text.is_empty() {
                ctx.copy_text(text);
            }
            return;
        }
        Action::Undo | Action::Redo => {
            let view = shared
                .lock()
                .workspace
                .view(viewer)
                .map(|(s, _)| s.document);
            if let Some(document) = view {
                shared.run(
                    ctx,
                    if action == Action::Undo {
                        Command::Undo(document)
                    } else {
                        Command::Redo(document)
                    },
                );
            }
            return;
        }
        Action::StepMatch { forward } => {
            return shared.update(ctx, |state| state.step_match(viewer, forward));
        }
        _ => {}
    }
    if let Action::ZoomBy(_, Some(position)) = action {
        return zoom_at(shared, ctx, viewer, action, position);
    }
    let commands = commands(&shared.lock(), viewer, action);
    for command in commands {
        shared.run(ctx, command);
    }
}

fn zoom_at(shared: &Shared, ctx: &Context, viewer: ViewerId, action: Action, position: Pos2) {
    let commands = commands(&shared.lock(), viewer, action);
    for command in commands {
        let state = shared.lock();
        // Both views borrow the state, so the zoomed one is made up front.
        let (Some(before), Some((subtab, _))) = (state.view(viewer), state.workspace.view(viewer))
        else {
            return;
        };
        let Command::SetZoom { zoom, .. } = command else {
            return;
        };
        let screen = state.screen(viewer);
        let after = View::new(
            &subtab.layout,
            subtab.anchor,
            zoom,
            screen.size,
            screen.pixels_per_point,
        );
        let scroll = after.keep_in_place(&before, position);
        drop(state);
        shared.run(ctx, command);
        if let Some((dx, dy)) = scroll {
            shared.run(ctx, Command::ScrollBy { viewer, dx, dy });
        }
    }
}

fn commands(state: &State, viewer: ViewerId, action: Action) -> Vec<Command> {
    let Some((subtab, document)) = state.workspace.view(viewer) else {
        return Vec::new();
    };
    let shown = state.workspace.viewers.get(&viewer).and_then(|v| v.subtab);
    if let Some(id) = shown {
        match action {
            Action::NewSubtab => {
                return vec![Command::NewSubtab {
                    viewer,
                    from: id,
                    destination: None,
                    name: None,
                }];
            }
            Action::CloseSubtab => return vec![Command::CloseSubtab(id)],
            Action::SwitchTool => {
                let tool = match subtab.tool {
                    Tool::Hand => Tool::SelectText,
                    Tool::SelectText => Tool::Hand,
                };
                return vec![Command::SetTool { viewer, tool }];
            }
            Action::SwitchSubtab { forward } => {
                let next = neighbor(state, id, forward);
                return next
                    .map(|subtab| Command::ShowSubtab { viewer, subtab })
                    .into_iter()
                    .collect();
            }
            _ => {}
        }
    }
    let Some(view) = state.view(viewer) else {
        return Vec::new();
    };
    let layout = &subtab.layout;
    let scroll =
        |scroll: Option<(f64, f64)>| scroll.map(|(dx, dy)| Command::ScrollBy { viewer, dx, dy });
    // Goes to a page and scrolls to its end.
    let end_of = |page: u32, command: Command| {
        let anchor = Anchor {
            x: subtab.anchor.x,
            ..Anchor::page_top(page)
        };
        let screen = state.screen(viewer);
        let (size, ratio) = (screen.size, screen.pixels_per_point);
        let there = View::new(layout, anchor, subtab.zoom, size, ratio);
        std::iter::once(command)
            .chain(scroll(there.scroll_to_end()))
            .collect()
    };
    let go_to = |page| Command::GoTo {
        viewer,
        destination: Destination { page, top: None },
    };
    let last = document.pages.len() as u32 - 1;
    let command = match action {
        Action::Scroll(dx, dy) => scroll(view.scroll_by(dx, dy)),
        Action::Line { forward, fast } => {
            let boost = if fast { state.settings.arrow_boost } else { 1 };
            let step = ARROW_STEP * f64::from(boost);
            scroll(view.scroll_by(0.0, if forward { step } else { -step }))
        }
        Action::Step { forward } => {
            if view.at_edge(forward) {
                return commands(state, viewer, Action::Turn { forward });
            }
            let height = f64::from(state.screen(viewer).size.y) * PAGE_STEP;
            let by = if forward { height } else { -height };
            scroll(view.scroll_by(0.0, by))
        }
        Action::Side { forward } => {
            let by = if forward { ARROW_STEP } else { -ARROW_STEP };
            let sideways = (!view.row_fits()).then(|| view.scroll_by(by, 0.0));
            scroll(sideways.flatten()).or_else(|| {
                if forward {
                    let next = layout.next_page(subtab.anchor.page);
                    next.map(|_| Command::NextPage(viewer))
                } else {
                    Some(Command::PreviousPage(viewer))
                }
            })
        }
        Action::Turn { .. } if layout.mode().is_continuous() => None,
        Action::Turn { forward: true } => {
            let next = layout.next_page(subtab.anchor.page);
            next.map(|_| Command::NextPage(viewer))
        }
        Action::Turn { forward: false } => match layout.previous_page(subtab.anchor.page) {
            Some(page) => return end_of(page, Command::PreviousPage(viewer)),
            None => None,
        },
        Action::Start => Some(go_to(0)),
        Action::End => return end_of(last, go_to(last)),
        Action::ZoomBy(1.0, _) => None,
        Action::ZoomBy(factor, _) => Some(Command::SetZoom {
            viewer,
            zoom: Zoom::Factor((view.zoom() * factor).clamp(MIN_ZOOM, MAX_ZOOM)),
        }),
        Action::Zoom(zoom) => Some(Command::SetZoom { viewer, zoom }),
        Action::Rotate => Some(Command::SetRotation {
            viewer,
            rotation: layout.rotation().clockwise(),
        }),
        Action::Back => Some(Command::Back(viewer)),
        Action::Forward => Some(Command::Forward(viewer)),
        _ => None,
    };
    command.into_iter().collect()
}

/// The next subtab of the same document that no other viewer shows.
fn neighbor(state: &State, shown: SubtabId, forward: bool) -> Option<SubtabId> {
    let document = state.workspace.subtabs.get(&shown)?.document;
    let free = |id: &SubtabId| *id == shown || state.workspace.viewer_of(*id).is_none();
    let subtabs = state.workspace.subtabs_of(document).map(|(id, _)| id);
    let subtabs: Vec<_> = subtabs.filter(free).collect();
    let index = subtabs.iter().position(|id| *id == shown)?;
    let step = if forward { 1 } else { subtabs.len() - 1 };
    Some(subtabs[(index + step) % subtabs.len()]).filter(|id| *id != shown)
}

/// Seconds without wheel input that end one flick.
const FLICK_PAUSE: f64 = 0.2;
/// Logical pixels a touchpad moves past the edge before the page turns.
const TURN_DISTANCE: f64 = 40.0;

/// Decides when a wheel or touchpad turns the page in the modes that show one
/// row. A wheel notch at the edge always turns it. A touchpad flick turns at most
/// one row, and none if it moved the page first.
#[derive(Clone, Copy, Debug, Default)]
pub struct Flick {
    last: f64,
    moved: bool,
    turned: bool,
    past: f64,
}

/// Wheel input of one frame. `dy` is positive down.
#[derive(Clone, Copy, Debug)]
pub struct Wheel {
    pub time: f64,
    pub dy: f64,
    /// A whole step of a mouse wheel arrived in this frame.
    pub notch: bool,
}

impl Flick {
    pub fn step(&mut self, wheel: Wheel, at_edge: bool) -> Option<Action> {
        if wheel.time - self.last > FLICK_PAUSE {
            *self = Self::default();
        }
        self.last = wheel.time;
        let forward = wheel.dy > 0.0;
        if wheel.notch {
            self.turned = at_edge;
            self.moved = true;
            if at_edge {
                return Some(Action::Turn { forward });
            }
        }
        if self.turned {
            return None;
        }
        if at_edge && !self.moved {
            self.past += wheel.dy;
            if self.past.abs() >= TURN_DISTANCE {
                self.turned = true;
                return Some(Action::Turn { forward });
            }
            return None;
        }
        self.moved = true;
        Some(Action::Scroll(0.0, wheel.dy))
    }
}

/// Wheel, touchpad and pinch input of this frame.
pub fn wheel_actions(ctx: &Context, shared: &Shared, viewer: ViewerId) -> Vec<Action> {
    let (scroll, zoom, pointer, time, notch) = ctx.input(|input| {
        let notch = input.events.iter().find_map(|event| match event {
            Event::MouseWheel {
                unit: MouseWheelUnit::Line | MouseWheelUnit::Page,
                delta,
                modifiers,
                ..
            } if delta.y.abs() >= 1.0
                && !modifiers.alt
                && !modifiers.ctrl
                && !modifiers.command =>
            {
                Some(-f64::from(delta.y))
            }
            _ => None,
        });
        (
            input.smooth_scroll_delta(),
            f64::from(input.zoom_delta()),
            input.pointer.hover_pos(),
            input.time,
            notch,
        )
    });
    let mut actions = Vec::new();
    if scroll.x != 0.0 {
        actions.push(Action::Scroll(-f64::from(scroll.x), 0.0));
    }
    let smooth = -f64::from(scroll.y);
    if smooth != 0.0 || notch.is_some() {
        let mut state = shared.lock();
        let view = state.workspace.view(viewer);
        let turns = view.is_some_and(|(subtab, _)| !subtab.layout.mode().is_continuous());
        if !turns {
            actions.push(Action::Scroll(0.0, smooth));
        } else {
            // The animation of a notch can start in the next frame.
            let dy = notch.filter(|_| smooth == 0.0).unwrap_or(smooth);
            let at_edge = state.view(viewer).is_some_and(|v| v.at_edge(dy > 0.0));
            if let Some(screen) = state.screens.get_mut(&viewer) {
                let wheel = Wheel {
                    time,
                    dy,
                    notch: notch.is_some(),
                };
                actions.extend(screen.flick.step(wheel, at_edge));
            }
        }
    }
    if zoom != 1.0 {
        actions.push(Action::ZoomBy(zoom, pointer));
    }
    actions
}

/// Closes the menu of this window after a click in another window or program.
/// egui sees only the clicks inside the window. Runs in the pass of the window.
pub fn close_left_menu(shared: &Shared, ctx: &Context) {
    let window = ctx.viewport_id();
    let (pressed, lost_focus) = ctx.input(|i| {
        let lost_focus = i.events.contains(&Event::WindowFocused(false));
        (i.pointer.any_pressed(), lost_focus)
    });
    let mut state = shared.lock();
    if pressed {
        // A click does not always move the focus.
        let viewers = state.workspace.viewers.keys().copied().map(viewport_id);
        let windows = viewers.chain([ViewportId::ROOT]);
        let others: Vec<_> = windows.filter(|other| *other != window).collect();
        for other in &others {
            ctx.request_repaint_of(*other);
        }
        state.left_menus.extend(others);
    }
    let left = state.left_menus.remove(&window);
    drop(state);
    if left || lost_focus {
        // A window has one open popup, so this closes any. `Popup::close_all`
        // would also close a menu that just opened in the other window.
        let none = Id::unique("no menu");
        Popup::open_id(ctx, none);
        Popup::close_id(ctx, none);
        ctx.request_repaint();
    }
}

/// Makes a wheel step with Shift longer in the window of the next pass. A wheel
/// without Shift or that zooms, a touchpad and the panel keep the speed of egui.
/// Alt takes the place of Shift for scrolling sideways.
pub fn set_wheel_speed(shared: &Shared, ctx: &Context, raw: &RawInput) {
    let zooms = raw.events.iter().any(|event| {
        matches!(event, Event::MouseWheel { modifiers, .. } if modifiers.ctrl || modifiers.command)
    });
    let shift = raw
        .events
        .iter()
        .any(|event| matches!(event, Event::MouseWheel { modifiers, .. } if modifiers.shift));
    let speed = if raw.viewport_id != ViewportId::ROOT && shift && !zooms {
        shared.lock().settings.wheel_boost as f32
    } else {
        1.0
    };
    let normal = InputOptions::default().line_scroll_speed;
    ctx.options_mut(|options| {
        options.input_options.line_scroll_speed = normal * speed;
        options.input_options.horizontal_scroll_modifier = Modifiers::ALT;
        options.input_options.vertical_scroll_modifier = Modifiers::NONE;
    });
}

/// Sorts the keys of a window before its pass: they stay, or they go to the
/// window that has the keyboard. See `Keyboard`.
pub fn route_keys(shared: &Shared, ctx: &Context, raw: &mut RawInput) {
    let mut state = shared.lock();
    let window = raw.viewport_id;
    let target = state.workspace.target().map(viewport_id);
    let (side, other_side, other) = if window == ViewportId::ROOT {
        (Side::Panel, Side::Viewer, target)
    } else {
        (Side::Viewer, Side::Panel, Some(ViewportId::ROOT))
    };
    let hidden = side == Side::Panel && !state.workspace.panel_visible;
    let to_hidden = side == Side::Viewer && !state.workspace.panel_visible;
    let keyboard = &mut state.keyboard;
    keyboard.passing &= !to_hidden;
    let sorted = keyboard.sorted.remove(&window).unwrap_or(0);
    let new = raw.events.split_off(sorted.min(raw.events.len()));
    let is_key = |event: &Event| {
        matches!(
            event,
            Event::Key { .. }
                | Event::Text(_)
                | Event::Ime(_)
                | Event::Paste(_)
                | Event::Copy
                | Event::Cut
        )
    };
    let sorted = raw.events.len();
    if side == Side::Panel || Some(window) == target {
        let mine = keyboard.passed.extract_if(.., |(to, _)| *to == side);
        raw.events.extend(mine.map(|(_, event)| event));
    }
    let received = raw.events.len() > sorted;
    for event in new {
        // The window got the focus.
        if matches!(
            event,
            Event::PointerButton { pressed: true, .. } | Event::WindowFocused(true)
        ) {
            keyboard.passing = false;
            keyboard.typed_in = side;
        }
        if !is_key(&event) {
            raw.events.push(event);
            continue;
        }
        // A release belongs to the window that got the press.
        let release = match &event {
            Event::Key {
                key,
                pressed: false,
                ..
            } => Some(keyboard.held.remove(key)),
            _ => None,
        };
        // Keys that arrive where they were passed to show that the focus moved.
        keyboard.passing &= keyboard.typed_in == side;
        keyboard.typed_in = side;
        match other {
            Some(other) if release.unwrap_or(keyboard.passing || hidden) => {
                if let Event::Key {
                    key, pressed: true, ..
                } = &event
                {
                    keyboard.held.insert(*key);
                }
                keyboard.passed.push((other_side, event));
                ctx.request_repaint_of(other);
            }
            _ => raw.events.push(event),
        }
    }
    let receives = side == Side::Panel || Some(window) == target;
    if receives && keyboard.typed_in != side {
        raw.focused |= keyboard.passing || received;
    }
    keyboard.sorted.insert(window, raw.events.len());
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shortcuts_need_their_exact_modifiers() {
        assert_eq!(shortcut(Key::F, CTRL), Some(Action::Find));
        assert_eq!(shortcut(Key::F, NONE), None);
        assert_eq!(shortcut(Key::F, CTRL_SHIFT), None);
        assert_eq!(shortcut(Key::ArrowLeft, Modifiers::ALT), Some(Action::Back));
        assert_eq!(movement(Key::ArrowDown, Modifiers::ALT), None);
        let zoom_in = Some(Action::ZoomBy(ZOOM_STEP, None));
        assert_eq!(shortcut(Key::Plus, NONE), zoom_in);
        assert_eq!(shortcut(Key::Plus, Modifiers::SHIFT), zoom_in);
        assert_eq!(shortcut(Key::Minus, Modifiers::SHIFT), None);
        assert_eq!(movement(Key::A, NONE), None);
        assert_eq!(movement(Key::PageDown, Modifiers::SHIFT), None);
    }

    fn flick(
        flick: &mut Flick,
        start: f64,
        frames: usize,
        at_edge: impl Fn(usize) -> bool,
    ) -> usize {
        let turns = (0..frames).filter(|frame| {
            let wheel = Wheel {
                time: start + *frame as f64 / 60.0,
                dy: 25.0,
                notch: false,
            };
            matches!(
                flick.step(wheel, at_edge(*frame)),
                Some(Action::Turn { .. })
            )
        });
        turns.count()
    }

    #[test]
    fn a_touchpad_flick_turns_at_most_one_page() {
        let mut state = Flick::default();
        assert_eq!(flick(&mut state, 1.0, 60, |_| true), 1);
        // A flick that scrolled to the edge stops there. The next one turns.
        assert_eq!(flick(&mut state, 5.0, 60, |frame| frame > 10), 0);
        assert_eq!(flick(&mut state, 9.0, 60, |_| true), 1);
    }

    #[test]
    fn each_wheel_notch_at_the_edge_turns_one_page() {
        let mut state = Flick::default();
        let mut turns = 0;
        for frame in 0..40 {
            let wheel = Wheel {
                time: 1.0 + f64::from(frame) / 60.0,
                dy: 5.0,
                notch: frame % 10 == 0,
            };
            let action = state.step(wheel, true);
            turns += usize::from(matches!(action, Some(Action::Turn { .. })));
            assert!(!matches!(action, Some(Action::Scroll(..))));
        }
        assert_eq!(turns, 4);
    }

    #[test]
    fn the_list_has_every_shortcut() {
        let ctx = Context::default();
        let rows = all_shortcuts(&ctx);
        for (modifiers, key, action) in SHORTCUTS.iter().chain(&MOVEMENT) {
            let keys = ctx.format_shortcut(&KeyboardShortcut::new(*modifiers, *key));
            let row = rows.iter().find(|(name, _)| *name == action.name());
            let all = &row.unwrap().1;
            assert!(all.split(", ").any(|k| k == keys), "{keys} is not in {all}");
        }
    }
}
