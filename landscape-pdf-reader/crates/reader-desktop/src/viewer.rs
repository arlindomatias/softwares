//! One viewer window: the page surface and its input.

use std::sync::Arc;

use eframe::egui::{
    self, Color32, CursorIcon, Event, Key, PointerButton, Popup, Pos2, Rect, Role, Sense,
    TextureId, Vec2, WidgetInfo, pos2, vec2,
};
use reader_core::layout::TileSource;
use reader_core::protocol::{Link, LinkTarget, TileKey, web_address};
use reader_core::selection::{self, Selection};
use reader_core::workspace::{Command, DocumentState, NightMode, Tool};
use reader_core::{Colors, Destination, DocumentId, SubtabId, ViewerId};

use crate::bench;
use crate::input::{
    Action, act, close_left_menu, is_full_screen, key_actions, keys, wheel_actions,
};
use crate::overlay;
use crate::state::{Shared, Side, State, WORKER_LOST};
use crate::tiles::CACHE_BYTES;
use crate::view::View;

const MATCH: Color32 = Color32::from_rgba_premultiplied(90, 75, 0, 90);
const SELECTED: Color32 = Color32::from_rgba_premultiplied(20, 60, 120, 100);
/// The most logical pixels a frame scrolls while a selection leaves the viewer.
const DRAG_SCROLL: f32 = 24.0;
const BAR_WIDTH: f32 = 12.0;
/// The least length of the handle of the scroll bar.
const BAR_LENGTH: f32 = 30.0;
const CURRENT_MATCH: Color32 = Color32::from_rgba_premultiplied(130, 60, 0, 130);

pub fn show(ui: &mut egui::Ui, shared: &Arc<Shared>, viewer: ViewerId) {
    let ctx = ui.ctx().clone();
    let area = ui.max_rect();
    bench::pass_started(shared, &ctx, viewer);
    close_left_menu(shared, &ctx);
    let mut state = shared.lock();
    state.keyboard.sorted.remove(&ctx.viewport_id());
    ui.painter()
        .rect_filled(area, 0.0, background(state.workspace.night));
    if !state.workspace.viewers.contains_key(&viewer) {
        return;
    }
    let resized = set_size(&mut state, viewer, area.size(), ctx.pixels_per_point());
    if !is_full_screen(&ctx, ctx.viewport_id())
        && let Some(screen) = state.screens.get_mut(&viewer)
    {
        screen.window_size = area.size();
    }
    drop(state);
    if resized {
        // The panel shows the zoom of a fit.
        ctx.request_repaint_of(egui::ViewportId::ROOT);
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

    for action in input(ui, shared, viewer, area) {
        act(shared, &ctx, Side::Viewer, Some(viewer), action);
    }
    let complete = draw(ui, &mut shared.lock(), viewer, area);
    if shared.lock().settings.scroll_bar {
        scroll_bar(ui, shared, viewer, area);
    }
    bench::pass_ended(shared, &ctx, viewer, complete);
}

/// Lies over the right edge, so that it never changes the size of the page.
fn scroll_bar(ui: &egui::Ui, shared: &Shared, viewer: ViewerId, area: Rect) {
    let Some(bar) = shared.lock().view(viewer).and_then(|v| v.scroll_bar()) else {
        return;
    };
    let track = area.with_min_x(area.right() - BAR_WIDTH);
    let length = (track.height() * bar.part as f32).clamp(BAR_LENGTH, track.height());
    let free = track.height() - length;
    let top = track.top() + free * bar.position as f32;
    let handle = Rect::from_min_size(pos2(track.left(), top), vec2(BAR_WIDTH, length));

    let sense = Sense::CLICK | Sense::DRAG;
    let response = ui.interact(track, ui.scope_id().with("scroll bar"), sense);
    response.widget_info(|| WidgetInfo::labeled(Role::ScrollBar, true, "Scroll bar"));
    // The distance from the pointer to the top of the handle.
    let grip = response.id.with("grip");
    let (pressed, released, pointer) = ui.input(|i| {
        let pointer = &i.pointer;
        (
            pointer.primary_pressed(),
            pointer.primary_released(),
            pointer.interact_pos(),
        )
    });
    if let Some(pointer) = pointer.filter(|_| free > 0.0) {
        if pressed && response.is_pointer_button_down_on() {
            let inside = handle.contains(pointer).then_some(pointer.y - top);
            ui.data_mut(|data| data.insert_temp(grip, inside.unwrap_or(length / 2.0)));
        }
        // The pointer can move and go up in one frame, so that frame counts too.
        let held: Option<f32> = ui.data(|data| data.get_temp(grip));
        if let Some(held) = held {
            let position = f64::from((pointer.y - held - track.top()) / free);
            let dy = bar.distance(position);
            shared.run(
                ui.ctx(),
                Command::ScrollBy {
                    viewer,
                    dx: 0.0,
                    dy,
                },
            );
        }
    }
    if released {
        ui.data_mut(|data| data.remove_temp::<f32>(grip));
    }

    let active = response.hovered() || response.is_pointer_button_down_on();
    let gray = Color32::from_gray(if active { 90 } else { 120 });
    let track_color = Color32::from_black_alpha(if active { 50 } else { 25 });
    ui.painter().rect_filled(track, 0.0, track_color);
    ui.painter().rect_filled(handle.shrink(2.0), 4.0, gray);
}

fn background(night: NightMode) -> Color32 {
    match night {
        NightMode::Off => Color32::from_gray(150),
        NightMode::On | NightMode::OriginalPages => Color32::from_gray(14),
    }
}

/// Returns whether the viewer has a new size.
fn set_size(state: &mut State, viewer: ViewerId, size: Vec2, pixels_per_point: f32) -> bool {
    let screen = state.screens.entry(viewer).or_default();
    let changed = (screen.size, screen.pixels_per_point) != (size, pixels_per_point);
    (screen.size, screen.pixels_per_point) = (size, pixels_per_point);
    changed
}

/// Handles the pointer and returns the actions of this frame.
fn input(ui: &egui::Ui, shared: &Arc<Shared>, viewer: ViewerId, area: Rect) -> Vec<Action> {
    let ctx = ui.ctx();
    // Keys and clicks belong to an open menu first.
    let menu_open = Popup::is_any_open(ctx);
    let mut actions = Vec::new();
    if !menu_open {
        actions = key_actions(ctx, Side::Viewer);
        actions.extend(wheel_actions(ctx, shared, viewer));
        // During a drag, Escape only cancels the drag.
        let leaves = ctx.input(|i| i.key_pressed(Key::Escape) && !i.pointer.any_down());
        if leaves && is_full_screen(ctx, ctx.viewport_id()) {
            actions.push(Action::FullScreen);
        }
    }

    // Without keyboard focus, Space and Enter never count as clicks.
    let sense = Sense::CLICK | Sense::DRAG;
    let surface = ui.interact(area, ui.scope_id().with("page"), sense);
    surface.widget_info(|| WidgetInfo::labeled(Role::Image, true, "Page"));
    let origin = area.min.to_vec2();
    let link_at = |position: Option<Pos2>| {
        let state = shared.lock();
        position.and_then(|p| state.link_at(viewer, p - origin).cloned())
    };
    let annotation_at = |position: Option<Pos2>| {
        let state = shared.lock();
        position.and_then(|p| overlay::at(&state, viewer, p - origin))
    };
    let tool = shared.lock().workspace.view(viewer).map(|(s, _)| s.tool);
    let space = !menu_open && !ctx.text_edit_focused() && ctx.input(|i| i.key_down(Key::Space));
    let hand = space || tool != Some(Tool::SelectText);
    // While Ctrl is down, the pointer only follows links.
    let follows = !menu_open && !space && ctx.input(|i| i.modifiers.ctrl);

    // The tool at the start of a drag decides what the whole drag does.
    let now = match () {
        () if follows => Drag::Nothing,
        () if hand => Drag::Pan,
        () => Drag::Select,
    };
    let pans = surface.id.with("pans");
    if surface.drag_started_by(PointerButton::Primary) {
        ctx.data_mut(|data| data.insert_temp(pans, now));
    }
    let kind = ctx.data(|data| data.get_temp(pans)).unwrap_or(now);
    let panning = surface.dragged_by(PointerButton::Primary) && kind == Drag::Pan;
    if panning {
        let drag = surface.drag_delta();
        actions.push(Action::Scroll(-f64::from(drag.x), -f64::from(drag.y)));
    }

    let dropped = surface.drag_stopped_by(PointerButton::Primary) && kind == Drag::Select;
    // The pointer can move and go up in one frame.
    let selecting = surface.dragged_by(PointerButton::Primary) && kind == Drag::Select || dropped;
    let started = surface.id.with("selection start");
    if selecting && surface.drag_started() {
        let position = ctx.input(|i| i.pointer.press_origin());
        let start = position.and_then(|p| shared.lock().page_point(viewer, p - origin));
        ctx.data_mut(|data| data.insert_temp(started, start.zip(shown_subtab(shared, viewer))));
    }
    let start: Option<((u32, Pos2), SubtabId)> = ctx.data(|data| data.get_temp(started)).flatten();
    // The panel can change the subtab during a drag.
    let start = start.filter(|(_, subtab)| shown_subtab(shared, viewer) == Some(*subtab));
    if selecting
        && let Some((start, _)) = start
        && let Some(position) = surface.interact_pointer_pos()
    {
        let state = shared.lock();
        let end = state.page_point(viewer, position - origin);
        let carets = (state.caret(viewer, start)).zip(end.and_then(|end| state.caret(viewer, end)));
        drop(state);
        if let Some((start, end)) = carets {
            let selection = Selection::new(start, end);
            shared.run(ctx, Command::Select { viewer, selection });
        }
        let past = (position.y - area.bottom()).max(0.0) + (position.y - area.top()).min(0.0);
        if past != 0.0 && !dropped {
            let dy = past.clamp(-DRAG_SCROLL, DRAG_SCROLL);
            actions.push(Action::Scroll(0.0, f64::from(dy)));
            ctx.request_repaint();
        }
    }
    let mut state = shared.lock();
    if selecting && !dropped {
        state.selecting = Some(viewer);
        drop(state);
    } else {
        let ended = state.selecting == Some(viewer);
        drop(state);
        if ended {
            shared.update(ctx, |state| state.selection_ended(viewer));
        }
    }
    if dropped && let Some(((page, _), _)) = start {
        let empty = shared
            .lock()
            .text(viewer, page)
            .is_some_and(<[_]>::is_empty);
        if empty {
            let error = format!("Page {} has no text to select.", page + 1);
            shared.fail(ctx, error);
        }
    }

    let hovered = link_at(surface.hover_pos());
    if surface.hovered() || surface.dragged() {
        let on_page_link = matches!(&hovered, Some(link) if page_of(link).is_some());
        ctx.set_cursor_icon(if panning {
            CursorIcon::Grabbing
        } else if follows && !selecting {
            match hovered {
                Some(_) => CursorIcon::PointingHand,
                None => CursorIcon::Default,
            }
        } else if !space && (on_page_link || hand && annotation_at(surface.hover_pos()).is_some()) {
            CursorIcon::PointingHand
        } else if hand {
            CursorIcon::Grab
        } else {
            CursorIcon::Text
        });
    }
    if let Some(Link {
        target: LinkTarget::Web(address),
        ..
    }) = &hovered
        && !menu_open
    {
        let text = format!("{address}\nCtrl and click to open it in the browser");
        surface.clone().on_hover_text_at_pointer(text);
    }
    if surface.clicked() && !menu_open && !hand && !follows {
        let selection = None;
        shared.run(ctx, Command::Select { viewer, selection });
    }
    if surface.clicked() && !menu_open && !space {
        let position = surface.interact_pointer_pos();
        let link = link_at(position);
        if let Some(destination) = link.as_ref().and_then(page_of) {
            shared.run(
                ctx,
                Command::GoTo {
                    viewer,
                    destination,
                },
            );
        } else if follows {
            if let Some(LinkTarget::Web(address)) = link.map(|link| link.target)
                && let Some(address) = web_address(&address)
            {
                shared.browse(ctx, address.into());
            }
        } else {
            let document = shared.lock().workspace.view(viewer).map(|v| v.0.document);
            let chosen = document.zip(annotation_at(position));
            shared.update(ctx, |state| state.choose(Some(viewer), chosen));
        }
    }
    let menu_point = surface.id.with("menu point");
    let menu_link = surface.id.with("menu link");
    if surface.secondary_clicked() {
        let link = link_at(surface.interact_pointer_pos()).filter(|link| page_of(link).is_some());
        let link = shown_subtab(shared, viewer).zip(link);
        ctx.data_mut(|data| data.insert_temp(menu_link, link));
        let state = shared.lock();
        let point = surface.interact_pointer_pos().and_then(|position| {
            let position = position - origin;
            state.view(viewer)?.page_at(position)?;
            let document = state.workspace.view(viewer)?.0.document;
            Some((document, state.page_point(viewer, position)?))
        });
        drop(state);
        ctx.data_mut(|data| data.insert_temp(menu_point, point));
    }
    surface.context_menu(|ui| {
        // The panel can change the subtab while the menu is open.
        let link: Option<(SubtabId, Link)> = ui.data(|data| data.get_temp(menu_link)).flatten();
        if let Some((subtab, link)) = link {
            link_menu(ui, shared, viewer, subtab, &link);
            ui.separator();
        }
        let selection = (shared.lock().workspace.view(viewer)).and_then(|(s, _)| s.selection);
        if selection.is_some() {
            if (ui.add(egui::Button::new("Copy").shortcut_text("Ctrl+C"))).clicked() {
                actions.push(Action::Copy);
            }
            ui.separator();
        }
        let point: Option<(DocumentId, (u32, Pos2))> =
            ui.data(|data| data.get_temp(menu_point)).flatten();
        if let Some((document, point)) = point {
            let allowed = shared.lock().can_annotate(document);
            let button = egui::Button::new("Add Note Here");
            let response = ui.add_enabled(allowed.is_ok(), button);
            if response
                .on_disabled_hover_text(allowed.err().unwrap_or_default())
                .clicked()
            {
                let make = |state: &mut State| state.add_point(document, point);
                shared.write_note(ui.ctx(), document, make);
            }
            ui.separator();
        }
        let shortcut = keys(ui.ctx(), Action::TogglePanel);
        let button = egui::Button::new("Show Control Panel").shortcut_text(shortcut);
        if ui.add(button).clicked() {
            // The panel can be covered. This never hides it.
            shared.run(ui.ctx(), Command::ShowPanel);
        }
    });
    actions
}

/// What a drag with the primary button does.
#[derive(Clone, Copy, PartialEq)]
enum Drag {
    Pan,
    Select,
    Nothing,
}

/// Where a link inside the document leads.
fn page_of(link: &Link) -> Option<Destination> {
    match &link.target {
        LinkTarget::Page(destination) => Some(*destination),
        LinkTarget::Web(_) => None,
    }
}

fn shown_subtab(shared: &Shared, viewer: ViewerId) -> Option<SubtabId> {
    shared.lock().workspace.viewers.get(&viewer)?.subtab
}

fn link_menu(ui: &mut egui::Ui, shared: &Shared, viewer: ViewerId, subtab: SubtabId, link: &Link) {
    let destination = page_of(link);
    let name = Some(link.text.clone());
    if ui.button("Open Link in New Subtab").clicked() {
        shared.run(
            ui.ctx(),
            Command::NewSubtab {
                viewer,
                from: subtab,
                destination,
                name,
            },
        );
    } else if ui.button("Open Link in New Viewer").clicked() {
        shared.run(
            ui.ctx(),
            Command::OpenInNewViewer {
                subtab,
                destination,
                name,
            },
        );
    }
}

/// Draws the visible pages. Returns whether every visible tile was drawn.
fn draw(ui: &egui::Ui, state: &mut State, viewer: ViewerId, area: Rect) -> bool {
    let ctx = ui.ctx();
    let colors = state.colors();
    let mut wanted = Vec::new();
    let mut marks = Vec::new();
    let mut boxes = Vec::new();
    let mut note = None;
    if let Some(view) = state.view(viewer)
        && let Some((subtab, document)) = state.workspace.view(viewer)
    {
        wanted = view.visible_tiles(TileSource {
            document: subtab.document,
            revision: document.revision,
            colors,
        });
        for page in view.visible_pages() {
            boxes.push(view.page_rect(page).translate(area.min.to_vec2()));
        }
        marks = matches(state, &view, viewer);
        marks.extend(selected(state, &view, viewer));
    } else if let Some((_, document)) = state.workspace.view(viewer) {
        note = Some(match &document.state {
            DocumentState::Ready => "This PDF has no pages",
            DocumentState::Loading => "Opening...",
            DocumentState::Failed(error) if error.needs_password() => {
                "This PDF needs a password. Enter it in the Control Panel."
            }
            DocumentState::Failed(_) => "This PDF could not be opened",
        });
    }

    let paper = match colors {
        Colors::Original => Color32::WHITE,
        Colors::Night => Color32::from_gray(30),
    };
    for page in boxes {
        ui.painter().rect_filled(page, 0.0, paper);
    }
    let mut complete = !wanted.is_empty();
    let mut settled = complete;
    let mut stretched = Vec::new();
    let mut sharp = Vec::new();
    for tile in &wanted {
        if let Some(texture) = state.tiles.texture(ctx, tile) {
            sharp.push((*tile, texture));
            continue;
        }
        complete = false;
        settled &= state.tiles.has_failed(tile);
        if stretched
            .last()
            .is_none_or(|(t, _): &(TileKey, _)| t.page != tile.page)
        {
            for other in state.tiles.other_scales(tile) {
                if let Some(texture) = state.tiles.texture(ctx, &other) {
                    stretched.push((other, texture));
                }
            }
        }
    }
    if let Some(view) = state.view(viewer) {
        for (tile, texture) in stretched.into_iter().chain(sharp) {
            let rect = view.tile_rect(&tile).translate(area.min.to_vec2());
            paint(ui, texture, rect);
        }
    }
    overlay::draw(ui, state, viewer, area);
    for (rect, color) in marks {
        ui.painter()
            .rect_filled(rect.translate(area.min.to_vec2()), 1.0, color);
    }
    if let Some(note) = note {
        message(ui, area, note);
    }
    if state.worker_lost {
        let bar = Rect::from_min_size(area.min, vec2(area.width(), 40.0));
        ui.painter().rect_filled(bar, 0.0, Color32::DARK_RED);
        message(ui, bar, WORKER_LOST);
    }
    let messages = state.tiles.show(viewer, wanted);
    state.tiles.evict(CACHE_BYTES);
    state.send(messages);
    // Fast scrolling must not fill the worker's queue with the links it passes.
    if settled {
        state.request_links(viewer);
        state.request_texts(viewer);
    }
    complete
}

/// Where the matches on the visible pages are.
fn matches(state: &State, view: &View, viewer: ViewerId) -> Vec<(Rect, Color32)> {
    let mut marks = Vec::new();
    let Some((subtab, document)) = state.workspace.view(viewer) else {
        return marks;
    };
    let Some(search) = state.searches.get(&subtab.document) else {
        return marks;
    };
    for (page, found) in search.pages.range(view.visible_pages()) {
        let Some(size) = document.pages.get(*page as usize) else {
            continue;
        };
        for (index, found) in found.iter().enumerate() {
            let color = if search.current == Some((*page, index)) {
                CURRENT_MATCH
            } else {
                MATCH
            };
            for rect in &found.rects {
                let rect = subtab.layout.rotation().rect(*rect, *size);
                marks.push((view.part_rect(*page, rect).expand(1.0), color));
            }
        }
    }
    marks
}

/// Where the selected text on the visible pages is.
fn selected(state: &State, view: &View, viewer: ViewerId) -> Vec<(Rect, Color32)> {
    let mut marks = Vec::new();
    let Some((subtab, document)) = state.workspace.view(viewer) else {
        return marks;
    };
    let Some(selected) = subtab.selection else {
        return marks;
    };
    for page in view.visible_pages() {
        let (Some(glyphs), Some(size)) =
            (state.text(viewer, page), document.pages.get(page as usize))
        else {
            continue;
        };
        for rect in selection::rects(glyphs, selected.on_page(page, glyphs.len())) {
            let rect = subtab.layout.rotation().rect(rect, *size);
            marks.push((view.part_rect(page, rect), SELECTED));
        }
    }
    marks
}

fn paint(ui: &egui::Ui, texture: TextureId, rect: Rect) {
    let whole = Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0));
    ui.painter().image(texture, rect, whole, Color32::WHITE);
}

fn message(ui: &egui::Ui, area: Rect, text: &str) {
    ui.painter().text(
        area.center(),
        egui::Align2::CENTER_CENTER,
        text,
        egui::FontId::proportional(16.0),
        Color32::WHITE,
    );
}
