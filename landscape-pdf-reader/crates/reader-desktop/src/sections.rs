//! The sections of the panel: Chapters, Pages, Notes, Search results and Chat.

use std::collections::{HashMap, HashSet};

use eframe::egui::text::{LayoutJob, TextFormat};
use eframe::egui::{
    self, Align2, Color32, CursorIcon, Key, Label, Rect, RichText, Role, ScrollArea, Sense,
    StrokeKind, TextStyle, TextureId, UiBuilder, Vec2, WidgetInfo, pos2, vec2,
};
use reader_core::annotations::{Annotation, AnnotationId, Kind};
use reader_core::protocol::{OutlineItem, TileKey};
use reader_core::workspace::{Command, Document, DocumentState, Subtab, Workspace};
use reader_core::{Colors, Destination, DocumentId, PageSize, Rotation, SubtabId, ViewerId};

use crate::chat_pane::{self, ChatPane};
use crate::input::{Action, keys};
use crate::list::{self, Event, Row};
use crate::overlay;
use crate::panel::{Cx, icon};
use crate::search::{Line, Status};
use crate::state::page_label;

const COUNT: usize = 5;
const NAMES: [&str; COUNT] = ["Chapters", "Pages", "Notes", "Search results", "Chat"];
const CHAPTERS: usize = 0;
const PAGES: usize = 1;
const NOTES: usize = 2;
const SEARCH: usize = 3;
const CHAT: usize = 4;
const HEADER: f32 = 26.0;
const DIVIDER: f32 = 6.0;
/// The smallest heights of open sections.
const MIN_BODY: [f32; COUNT] = [90.0, 90.0, 90.0, 90.0, 220.0];
/// Outlines with more lines start with only the top level open.
const LONG_OUTLINE: usize = 50;
const THUMBNAIL_WIDTH: f32 = 112.0;
const THUMBNAIL_HEIGHT: f32 = 148.0;
/// Letters of context shown before a match.
const CONTEXT: usize = 24;

pub struct Sections {
    open: [bool; COUNT],
    /// Shares of the free height.
    weights: [f32; COUNT],
    chapters: HashMap<DocumentId, Chapters>,
    /// The page last scrolled into view in Pages.
    page: Option<(SubtabId, u32)>,
    /// The document whose Notes show those of an earlier version.
    reviewed: Option<DocumentId>,
    chat: ChatPane,
}

impl Default for Sections {
    fn default() -> Self {
        Self {
            open: [true, false, false, false, false],
            weights: [1.0, 1.0, 1.0, 1.0, 3.0],
            chapters: HashMap::new(),
            page: None,
            reviewed: None,
            chat: ChatPane::default(),
        }
    }
}

#[derive(Default)]
struct Chapters {
    closed: HashSet<usize>,
    /// The subtab and chapter last scrolled into view.
    current: Option<(SubtabId, Option<usize>)>,
}

/// Shares the free height between the open sections.
fn body_heights(free: f32, open: [bool; COUNT], weights: [f32; COUNT]) -> [f32; COUNT] {
    let mut heights = [0.0; COUNT];
    let mut free = free;
    let mut rest: Vec<usize> = (0..COUNT).filter(|i| open[*i]).collect();
    // Sections whose share is too small take the minimum first.
    loop {
        let total: f32 = rest.iter().map(|i| weights[*i]).sum();
        let share = |i: usize| free * weights[i] / total;
        let Some(place) = rest.iter().position(|i| share(*i) < MIN_BODY[*i]) else {
            for i in rest {
                heights[i] = share(i).floor();
            }
            return heights;
        };
        let small = rest.remove(place);
        heights[small] = MIN_BODY[small];
        free = (free - MIN_BODY[small]).max(0.0);
        if rest.is_empty() {
            return heights;
        }
    }
}

/// Moves the divider below section `above` by `dy`.
fn drag_divider(heights: [f32; COUNT], above: usize, below: usize, dy: f32) -> [f32; COUNT] {
    let mut weights = heights;
    let dy = dy.clamp(
        (MIN_BODY[above] - heights[above]).min(0.0),
        (heights[below] - MIN_BODY[below]).max(0.0),
    );
    weights[above] += dy;
    weights[below] -= dy;
    weights
}

/// The outline lines to show, given the closed ones.
fn visible_chapters(items: &[OutlineItem], closed: &HashSet<usize>) -> Vec<usize> {
    let mut visible = Vec::new();
    let mut hidden_below = u32::MAX;
    for (index, item) in items.iter().enumerate() {
        if item.depth > hidden_below {
            continue;
        }
        hidden_below = if closed.contains(&index) {
            item.depth
        } else {
            u32::MAX
        };
        visible.push(index);
    }
    visible
}

fn has_children(items: &[OutlineItem], index: usize) -> bool {
    let next = items.get(index + 1);
    next.is_some_and(|next| next.depth > items[index].depth)
}

/// The lines above `index` that contain it, the closest first.
fn ancestors(items: &[OutlineItem], index: usize) -> Vec<usize> {
    let mut depth = items[index].depth;
    let mut found = Vec::new();
    for above in (0..index).rev() {
        if items[above].depth < depth {
            depth = items[above].depth;
            found.push(above);
        }
    }
    found
}

impl Sections {
    pub fn open_review(&mut self, document: DocumentId) {
        self.open[NOTES] = true;
        self.reviewed = Some(document);
    }

    pub fn open_search(&mut self) {
        self.open[SEARCH] = true;
    }

    pub fn show(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let documents = &cx.state.workspace.documents;
        self.chapters.retain(|id, _| documents.contains_key(id));

        let reveal = std::mem::take(&mut cx.state.chat.reveal);
        self.open[CHAT] |= reveal;
        let free = ui.available_height() - COUNT as f32 * HEADER;
        let heights = body_heights(free, self.open, self.weights);
        let total = heights.iter().sum::<f32>() + COUNT as f32 * HEADER;
        let mut thumbnails = Vec::new();
        ScrollArea::vertical()
            .id_salt("sections")
            .auto_shrink(false)
            .show(ui, |ui| {
                let (_, area) = ui.allocate_space(vec2(ui.available_width(), total));
                let mut top = area.top();
                let part = |top: f32, height| {
                    Rect::from_min_size(pos2(area.left(), top), vec2(area.width(), height))
                };
                for section in 0..COUNT {
                    let note = match section {
                        SEARCH => cx.search().map(|(_, search)| search.summary()),
                        NOTES => count_notes(cx),
                        CHAT => chat_pane::summary(cx),
                        _ => None,
                    };
                    self.header(ui, part(top, HEADER), section, note);
                    top += HEADER;
                    if heights[section] == 0.0 {
                        continue;
                    }
                    let body = part(top, heights[section]);
                    top += heights[section];
                    if reveal && section == CHAT {
                        ui.scroll_to_rect(body, None);
                    }
                    let inner = body.shrink2(vec2(2.0, 3.0));
                    let builder = UiBuilder::new().max_rect(inner).id_salt(NAMES[section]);
                    ui.scope_builder(builder, |ui| {
                        ui.set_clip_rect(ui.clip_rect().intersect(body));
                        match section {
                            CHAPTERS => self.chapters(ui, cx),
                            PAGES => thumbnails = self.pages(ui, cx),
                            NOTES => self.notes(ui, cx),
                            SEARCH => results(ui, cx),
                            _ => self.chat.show(ui, cx),
                        }
                    });
                    let below = (section + 1..COUNT).find(|i| heights[*i] > 0.0);
                    if let Some(below) = below {
                        self.divider(ui, body, heights, section, below);
                    }
                }
            });
        let messages = cx.state.tiles.show_thumbnails(thumbnails);
        cx.state.send(messages);
    }

    fn header(&mut self, ui: &egui::Ui, rect: Rect, section: usize, note: Option<String>) {
        let open = self.open[section];
        let id = ui.scope_id().with(("header", section));
        let response = ui.interact(rect, id, Sense::click());
        response.widget_info(|| {
            WidgetInfo::selected(Role::DisclosureTriangle, true, open, NAMES[section])
        });
        if response.clicked() {
            self.open[section] = !open;
            ui.ctx().request_repaint();
        }
        let visuals = ui.style().interact(&response);
        let fill = if response.hovered() || response.has_focus() {
            visuals.weak_bg_fill
        } else {
            ui.visuals().faint_bg_color
        };
        let stroke = visuals.bg_stroke;
        ui.painter().rect(
            rect.shrink(1.0),
            3.0,
            fill,
            stroke,
            egui::StrokeKind::Inside,
        );
        let arrow = Rect::from_min_size(rect.min + vec2(4.0, 0.0), vec2(16.0, rect.height()));
        list::triangle(ui, arrow, open, visuals.text_color());
        let text = |x, align, text, color| {
            let font = TextStyle::Button.resolve(ui.style());
            ui.painter()
                .text(pos2(x, rect.center().y), align, text, font, color)
        };
        let title = text(
            rect.left() + 24.0,
            egui::Align2::LEFT_CENTER,
            NAMES[section].to_owned(),
            visuals.text_color(),
        );
        if let Some(note) = note {
            let color = ui.visuals().weak_text_color();
            text(title.right() + 10.0, egui::Align2::LEFT_CENTER, note, color);
        }
    }

    /// The lower edge of a section. It moves with the pointer and the arrow keys.
    fn divider(
        &mut self,
        ui: &egui::Ui,
        body: Rect,
        heights: [f32; COUNT],
        above: usize,
        below: usize,
    ) {
        let rect = Rect::from_center_size(body.center_bottom(), vec2(body.width(), DIVIDER));
        let id = ui.scope_id().with(("divider", above));
        let response = ui
            .interact(rect, id, Sense::drag())
            .on_hover_and_drag_cursor(CursorIcon::ResizeVertical);
        let name = format!("Resize {} and {}", NAMES[above], NAMES[below]);
        response.widget_info(|| WidgetInfo::labeled(Role::Splitter, true, &name));
        let mut dy = response.drag_delta().y;
        if response.has_focus() {
            ui.memory_mut(|memory| {
                let filter = egui::EventFilter {
                    vertical_arrows: true,
                    ..Default::default()
                };
                memory.set_focus_lock_filter(id, filter);
            });
            let pressed = |key| ui.input(|i| i.key_pressed(key));
            dy +=
                20.0 * f32::from(pressed(Key::ArrowDown)) - 20.0 * f32::from(pressed(Key::ArrowUp));
        }
        if dy != 0.0 {
            // Closed sections keep a usual share for the next time they open.
            let average =
                heights.iter().sum::<f32>() / self.open.iter().filter(|o| **o).count() as f32;
            self.weights = drag_divider(heights, above, below, dy);
            for i in (0..COUNT).filter(|i| !self.open[*i]) {
                self.weights[i] = average;
            }
            ui.ctx().request_repaint();
        }
        if response.hovered() || response.dragged() || response.has_focus() {
            let stroke = ui.visuals().widgets.active.fg_stroke;
            ui.painter().hline(rect.x_range(), rect.center().y, stroke);
        }
    }

    fn chapters(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let Some((id, subtab, document)) = ready(ui, &cx.state.workspace, cx.target) else {
            return;
        };
        let Some(items) = &document.outline else {
            ui.weak("Loading chapters...");
            return;
        };
        if items.is_empty() {
            ui.horizontal_wrapped(|ui| {
                ui.label("This PDF has no chapters.");
                if ui.button("Show Pages").clicked() {
                    self.open[PAGES] = true;
                }
            });
            return;
        }
        let chapters = self.chapters.entry(subtab.document).or_insert_with(|| {
            let long = items.len() > LONG_OUTLINE;
            let parents = (0..items.len()).filter(|i| long && has_children(items, *i));
            Chapters {
                closed: parents.collect(),
                current: None,
            }
        });
        let current = document.current_chapter(subtab.anchor);
        let moved = chapters.current.replace((id, current)) != Some((id, current));
        if moved && let Some(current) = current {
            for parent in ancestors(items, current) {
                chapters.closed.remove(&parent);
            }
        }
        let visible = visible_chapters(items, &chapters.closed);
        // The closest line on screen when the chapter is inside a closed one.
        let marked = current.and_then(|current| {
            let lines = std::iter::once(current).chain(ancestors(items, current));
            lines.into_iter().find(|i| visible.binary_search(i).is_ok())
        });
        let reveal = marked
            .filter(|_| moved)
            .and_then(|marked| visible.binary_search(&marked).ok());
        let triangles = items.iter().any(|item| item.depth > 0);
        let row = |ui: &egui::Ui, line: usize| {
            let index = visible[line];
            let title = match items[index].title.trim() {
                "" => "Untitled",
                title => title,
            };
            let color = if Some(index) == marked {
                ui.visuals().selection.stroke.color
            } else {
                ui.visuals().text_color()
            };
            let open = has_children(items, index).then(|| !chapters.closed.contains(&index));
            Row {
                text: LayoutJob::single_section(title.into(), format(ui, color)),
                name: title.into(),
                depth: items[index].depth,
                open,
                selected: Some(index) == marked,
            }
        };
        let target = cx.target;
        let jobs = &mut *cx.jobs;
        let mut menu = |ui: &mut egui::Ui, line: usize| {
            let destination = items[visible[line]].destination;
            let name = Some(items[visible[line]].title.clone());
            let enabled = destination.is_some();
            let button = |ui: &mut egui::Ui, text| {
                ui.add_enabled(enabled, egui::Button::new(text)).clicked()
            };
            if button(ui, "Open in New Subtab")
                && let Some(viewer) = target
            {
                jobs.push(Box::new(move |shared, ctx| {
                    shared.run(
                        ctx,
                        Command::NewSubtab {
                            viewer,
                            from: id,
                            destination,
                            name,
                        },
                    );
                }));
            } else if button(ui, "Open in New Viewer") {
                let name = Some(items[visible[line]].title.clone());
                jobs.push(Box::new(move |shared, ctx| {
                    shared.run(
                        ctx,
                        Command::OpenInNewViewer {
                            subtab: id,
                            destination,
                            name,
                        },
                    );
                }));
            }
        };
        let event = list::show(
            ui,
            "chapters",
            visible.len(),
            reveal,
            triangles,
            row,
            Some(&mut menu),
        );
        let Some((line, event)) = event else {
            return;
        };
        let index = visible[line];
        match (event, items[index].destination) {
            (Event::Click, Some(destination)) => cx.go_to(destination),
            _ => {
                if has_children(items, index) && !chapters.closed.remove(&index) {
                    chapters.closed.insert(index);
                }
                ui.ctx().request_repaint();
            }
        }
    }

    fn notes(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let Some((id, subtab, document)) = ready(ui, &cx.state.workspace, cx.target) else {
            return;
        };
        let document_id = subtab.document;
        let Some(notes) = cx.state.notes.get(&document_id) else {
            return;
        };
        if self.reviewed == Some(document_id) && !notes.review.is_empty() {
            let mut back = false;
            ui.horizontal(|ui| {
                back = ui.button("Back").clicked();
                ui.weak("From an earlier version");
            });
            let mut earlier: Vec<_> = notes.review.iter().collect();
            earlier.sort_by_key(|a| a.page);
            let row = |ui: &egui::Ui, index: usize| note_row(ui, document, earlier[index], false);
            let event = list::show(ui, "earlier notes", earlier.len(), None, false, row, None);
            if let Some((index, _)) = event {
                let page = earlier[index].page;
                cx.go_to(Destination { page, top: None });
            }
            if back {
                self.reviewed = None;
            }
            return;
        }
        let Some(annotations) = document.annotations.as_ref() else {
            let reason = cx.state.can_annotate(document_id).err();
            ui.weak(reason.unwrap_or_default());
            return;
        };
        if notes.order.is_empty() {
            ui.weak("Select text to mark it, or right-click a page to add a note.");
            return;
        }
        let chosen = cx.state.chosen.filter(|(id, _)| *id == document_id);
        let chosen = chosen.map(|(_, id)| id);
        let seen = ui.make_persistent_id("chosen note");
        let moved = ui.data_mut(|data| {
            let last: &mut Option<AnnotationId> = data.get_temp_mut_or_default(seen);
            std::mem::replace(last, chosen) != chosen
        });
        let reveal = chosen
            .filter(|_| moved)
            .and_then(|chosen| notes.order.iter().position(|(_, id)| *id == chosen));
        let row = |ui: &egui::Ui, index: usize| {
            let id = notes.order[index].1;
            match annotations.get(id) {
                Some(annotation) => note_row(ui, document, annotation, chosen == Some(id)),
                None => Row::default(),
            }
        };
        let target = cx.target;
        let allowed = cx.state.can_annotate(document_id);
        let jobs = &mut *cx.jobs;
        let mut menu = |ui: &mut egui::Ui, index: usize| {
            let (page, note) = notes.order[index];
            let rects = annotations.get(note).map(|a| a.rects.as_slice());
            let top = rects.and_then(|rects| rects.first()).map(|rect| rect.top);
            let destination = Some(Destination { page, top });
            if ui.button("Open in New Subtab").clicked()
                && let Some(viewer) = target
            {
                let command = Command::NewSubtab {
                    viewer,
                    from: id,
                    destination,
                    name: None,
                };
                jobs.push(Box::new(move |shared, ctx| shared.run(ctx, command)));
            } else if ui.button("Open in New Viewer").clicked() {
                let command = Command::OpenInNewViewer {
                    subtab: id,
                    destination,
                    name: None,
                };
                jobs.push(Box::new(move |shared, ctx| shared.run(ctx, command)));
            } else if ui
                .add_enabled(allowed.is_ok(), egui::Button::new("Delete"))
                .clicked()
            {
                jobs.push(Box::new(move |shared, ctx| {
                    shared.update(ctx, |state| state.delete(document_id, note));
                }));
            }
        };
        let count = notes.order.len();
        let event = list::show(ui, "notes", count, reveal, false, row, Some(&mut menu));
        if let (Some((index, _)), Some(viewer)) = (event, target) {
            let note = notes.order[index].1;
            cx.update(move |state| state.show_annotation(viewer, document_id, note));
        }
    }

    /// Returns the thumbnails on screen.
    fn pages(&mut self, ui: &mut egui::Ui, cx: &mut Cx) -> Vec<TileKey> {
        let colors = cx.state.colors();
        let shown = ready(ui, &cx.state.workspace, cx.target);
        let Some((subtab_id, subtab, document)) = shown else {
            return Vec::new();
        };
        let (count, current) = (document.pages.len(), subtab.anchor.page as usize);
        let textures = &mut cx.state.tiles;
        let ratio = ui.ctx().pixels_per_point();
        let mut tiles = Vec::new();
        let mut clicked = None;
        let id = ui.make_persistent_id(("thumbnails", subtab.document));
        ui.spacing_mut().item_spacing.y = 0.0;
        let columns = (ui.available_width() / THUMBNAIL_WIDTH).floor().max(1.0) as usize;
        let area = ScrollArea::vertical().id_salt(id);
        let area = area.auto_shrink(false).animated(false);
        let moved =
            self.page.replace((subtab_id, current as u32)) != Some((subtab_id, current as u32));
        area.show_rows(ui, THUMBNAIL_HEIGHT, count.div_ceil(columns), |ui, rows| {
            let whole = ui.max_rect();
            let width = whole.width() / columns as f32;
            let top = whole.top() - rows.start as f32 * THUMBNAIL_HEIGHT;
            let cell = |page: usize| {
                let (row, column) = ((page / columns) as f32, (page % columns) as f32);
                let corner = pos2(whole.left() + column * width, top + row * THUMBNAIL_HEIGHT);
                Rect::from_min_size(corner, vec2(width, THUMBNAIL_HEIGHT))
            };
            if moved {
                ui.scroll_to_rect(cell(current), None);
            }
            let pages = rows.start * columns..(rows.end * columns).min(count);
            let shown = |page: &usize| {
                pages.contains(page) && ui.clip_rect().intersects(cell(*page).shrink(8.0))
            };
            let stored: Option<usize> = ui.data(|data| data.get_temp(id));
            let stop = stored
                .filter(shown)
                .or(Some(current).filter(shown))
                .or_else(|| pages.clone().find(shown));
            for page in pages.clone() {
                let page_id = id.with(page);
                let focused = ui.memory(|memory| memory.has_focus(page_id));
                let mut sense = Sense::CLICK;
                if focused || stop == Some(page) {
                    sense |= Sense::FOCUSABLE;
                }
                let response = ui.interact(cell(page), page_id, sense);
                let label = page_label(document, page as u32);
                response.widget_info(|| {
                    let name = format!("Page {label}");
                    WidgetInfo::selected(Role::ListBoxOption, true, page == current, name)
                });
                if response.clicked() {
                    clicked = Some(page as u32);
                    ui.data_mut(|data| data.insert_temp(id, page));
                }
                if focused && let Some(next) = list::move_focus(ui, id, page, count, columns.max(2))
                {
                    ui.scroll_to_rect(cell(next), None);
                }
                if !shown(&page) {
                    continue;
                }
                let points = document.pages[page];
                let (scale, size) = thumbnail_size(points, cell(page).size());
                let scale_milli = (scale * ratio * 1000.0).floor().max(1.0) as u32;
                let pixels = |points: f32| {
                    (f64::from(points) * f64::from(scale_milli) / 1000.0)
                        .ceil()
                        .max(1.0) as u32
                };
                let tile = TileKey {
                    document: subtab.document,
                    revision: document.revision,
                    page: page as u32,
                    rotation: Rotation::default(),
                    colors,
                    scale_milli,
                    x: 0,
                    y: 0,
                    width: pixels(points.width),
                    height: pixels(points.height),
                };
                tiles.push(tile);
                let texture = textures.texture(ui.ctx(), &tile);
                let night = colors == Colors::Night;
                let look = (label.as_str(), night, page == current);
                paint_thumbnail(ui, &response, size, texture, look);
            }
        });
        if let Some(page) = clicked {
            cx.go_to(Destination { page, top: None });
        }
        tiles
    }
}

fn count_notes(cx: &Cx) -> Option<String> {
    let (subtab, _) = cx.state.workspace.view(cx.target?)?;
    let notes = cx.state.notes.get(&subtab.document)?;
    (!notes.order.is_empty()).then(|| notes.order.len().to_string())
}

pub fn kind_name(kind: Kind) -> &'static str {
    match kind {
        Kind::Highlight => "Highlight",
        Kind::Underline => "Underline",
        Kind::StrikeOut => "Strike out",
        Kind::Point => "Note",
    }
}

/// Page, color, kind, note and marked text on one line.
fn note_row(ui: &egui::Ui, document: &Document, annotation: &Annotation, selected: bool) -> Row {
    let line = |text: &str, letters| {
        let start: String = text.chars().take(letters).collect();
        start.split_whitespace().collect::<Vec<_>>().join(" ")
    };
    let page = page_label(document, annotation.page);
    let kind = kind_name(annotation.kind);
    let (note, excerpt) = (line(&annotation.note, 200), line(&annotation.text, 200));
    let ink = overlay::INKS.iter().find(|(ink, _)| *ink == annotation.ink);
    let color = ink.map_or("", |(_, name)| *name);

    let normal = format(ui, ui.visuals().text_color());
    // Weak text is hard to read on the color of a selected row.
    let weak = match selected {
        true => normal.clone(),
        false => format(ui, ui.visuals().weak_text_color()),
    };
    let square = format(
        ui,
        overlay::line_color(annotation.ink, ui.visuals().dark_mode),
    );
    let mut text = LayoutJob::default();
    text.append(&page, 0.0, normal.clone());
    text.append("\u{25A0}", 8.0, square);
    text.append(kind, 4.0, weak.clone());
    if !note.is_empty() {
        text.append(&note, 8.0, normal);
    }
    if !excerpt.is_empty() {
        text.append(&format!("\u{201C}{excerpt}\u{201D}"), 8.0, weak);
    }
    Row {
        text,
        name: format!("Page {page}, {kind}, {color}: {note} {excerpt}").replace(":  ", ": "),
        selected,
        ..Row::default()
    }
}

/// The subtab of the target and its document. Writes a note when there is none.
fn ready<'a>(
    ui: &mut egui::Ui,
    workspace: &'a Workspace,
    target: Option<ViewerId>,
) -> Option<(SubtabId, &'a Subtab, &'a Document)> {
    let shown = target.and_then(|viewer| {
        let (subtab, document) = workspace.view(viewer)?;
        Some((workspace.viewers.get(&viewer)?.subtab?, subtab, document))
    });
    let shown = shown.filter(|(_, _, document)| {
        document.state == DocumentState::Ready && !document.pages.is_empty()
    });
    if shown.is_none() {
        ui.weak("Nothing to show yet.");
    }
    shown
}

/// The scale of a thumbnail and its size, in logical pixels.
fn thumbnail_size(page: PageSize, cell: Vec2) -> (f32, Vec2) {
    let space = cell - vec2(14.0, 28.0);
    let scale = (space.x / page.width).min(space.y / page.height);
    (scale, vec2(page.width, page.height) * scale)
}

fn paint_thumbnail(
    ui: &egui::Ui,
    response: &egui::Response,
    size: Vec2,
    texture: Option<TextureId>,
    (label, night, current): (&str, bool, bool),
) {
    let cell = response.rect;
    let visuals = ui.style().interact_selectable(response, current);
    if current || response.hovered() || response.has_focus() {
        let (fill, stroke) = (visuals.weak_bg_fill, visuals.bg_stroke);
        ui.painter()
            .rect(cell.shrink(2.0), 3.0, fill, stroke, StrokeKind::Inside);
    }
    let middle = cell.center() - vec2(0.0, 9.0);
    let page = Rect::from_center_size(middle, size);
    let paper = Color32::from_gray(if night { 30 } else { 255 });
    ui.painter().rect_filled(page, 0.0, paper);
    if let Some(texture) = texture {
        let whole = Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0));
        ui.painter().image(texture, page, whole, Color32::WHITE);
    }
    let edge = ui.visuals().widgets.noninteractive.bg_stroke;
    ui.painter()
        .rect_stroke(page, 0.0, edge, StrokeKind::Outside);
    ui.painter().text(
        cell.center_bottom() - vec2(0.0, 6.0),
        Align2::CENTER_BOTTOM,
        label,
        TextStyle::Small.resolve(ui.style()),
        visuals.text_color(),
    );
}

fn results(ui: &mut egui::Ui, cx: &mut Cx) {
    let Some((document_id, search)) = cx.search() else {
        ui.weak("Type in Find and press Enter.");
        return;
    };
    let Some(document) = cx.state.workspace.documents.get(&document_id) else {
        return;
    };
    let (running, empty) = (search.status == Status::Running, search.pages.is_empty());
    let mut step = None;
    let mut stop = false;
    ui.horizontal(|ui| {
        let previous = Action::StepMatch { forward: false };
        let next = Action::StepMatch { forward: true };
        let mut button = |ui: &mut egui::Ui, text, name, action| {
            if icon(ui, !empty, text, name, &keys(ui.ctx(), action)).clicked() {
                step = Some(action);
            }
        };
        button(ui, "\u{23F6}", "Previous match", previous);
        button(ui, "\u{23F7}", "Next match", next);
        if running {
            stop = ui.button("Stop").clicked();
        }
        ui.add(Label::new(format!("\u{201C}{}\u{201D}", search.query)).truncate());
    });
    if let Some(note) = search.note() {
        ui.add(Label::new(RichText::new(note).weak()).wrap());
    }
    let lines = search.lines();
    let row = |ui: &egui::Ui, index: usize| match lines[index] {
        Line::Page(page) => {
            let name = format!("Page {}", page_label(document, page));
            Row {
                text: LayoutJob::single_section(
                    name.clone(),
                    format(ui, ui.visuals().weak_text_color()),
                ),
                name,
                depth: 0,
                open: None,
                selected: false,
            }
        }
        Line::Match(place) => {
            let mut text = LayoutJob::default();
            let mut name = String::new();
            if let Some(found) = search.get(place) {
                let before = last_letters(&found.before, CONTEXT);
                let normal = format(ui, ui.visuals().text_color());
                let marked = TextFormat {
                    color: Color32::BLACK,
                    background: Color32::from_rgb(255, 214, 90),
                    ..normal.clone()
                };
                text.append(&before, 0.0, normal.clone());
                text.append(&found.text, 0.0, marked);
                text.append(&found.after, 0.0, normal);
                name = format!("{before}{}{}", found.text, found.after);
            }
            Row {
                text,
                name,
                depth: 1,
                open: None,
                selected: search.current == Some(place),
            }
        }
    };
    let marked = ui.make_persistent_id("current match");
    let moved = ui.data_mut(|data| {
        let last = data.get_temp_mut_or_default(marked);
        std::mem::replace(last, search.current) != search.current
    });
    let current = search.current.filter(|_| moved);
    let reveal =
        current.and_then(|place| lines.iter().position(|line| *line == Line::Match(place)));
    let event = list::show(ui, "results", lines.len(), reveal, false, row, None);
    let target = cx.target;
    if let Some((index, _)) = event
        && let Some(viewer) = target
    {
        let place = match lines[index] {
            Line::Match(place) => place,
            Line::Page(page) => (page, 0),
        };
        cx.jobs.push(Box::new(move |shared, ctx| {
            shared.update(ctx, |state| state.show_match(viewer, place));
        }));
    }
    if let Some(action) = step {
        cx.act(action);
    }
    if stop {
        cx.jobs.push(Box::new(move |shared, ctx| {
            shared.update(ctx, |state| state.stop_search(document_id));
        }));
    }
}

/// The end of a text, with a mark when letters were left out.
fn last_letters(text: &str, count: usize) -> String {
    let skipped = text.chars().count().saturating_sub(count);
    if skipped == 0 {
        return text.into();
    }
    let rest: String = text.chars().skip(skipped).collect();
    format!("\u{2026}{rest}")
}

fn format(ui: &egui::Ui, color: Color32) -> TextFormat {
    TextFormat::simple(TextStyle::Body.resolve(ui.style()), color)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn open_sections_share_the_height_and_keep_a_minimum() {
        let heights = body_heights(
            600.0,
            [true, false, false, true, false],
            [1.0, 1.0, 1.0, 2.0, 1.0],
        );
        assert_eq!(heights, [200.0, 0.0, 0.0, 400.0, 0.0]);
        let heights = body_heights(
            300.0,
            [true, true, false, true, false],
            [10.0, 1.0, 1.0, 1.0, 1.0],
        );
        assert_eq!(heights, [120.0, 90.0, 0.0, 90.0, 0.0]);
        let heights = body_heights(100.0, [true, true, false, false, false], [1.0; COUNT]);
        assert_eq!(heights, [90.0, 90.0, 0.0, 0.0, 0.0]);
        let heights = body_heights(400.0, [true, false, false, false, true], [1.0; COUNT]);
        assert_eq!(heights, [180.0, 0.0, 0.0, 0.0, 220.0]);
        assert_eq!(
            body_heights(100.0, [false; COUNT], [1.0; COUNT]),
            [0.0; COUNT]
        );
    }

    #[test]
    fn a_divider_stops_at_the_smallest_section() {
        let heights = [200.0, 0.0, 0.0, 300.0, 0.0];
        assert_eq!(
            drag_divider(heights, 0, 3, 50.0),
            [250.0, 0.0, 0.0, 250.0, 0.0]
        );
        assert_eq!(
            drag_divider(heights, 0, 3, 900.0),
            [410.0, 0.0, 0.0, 90.0, 0.0]
        );
        assert_eq!(
            drag_divider(heights, 0, 3, -900.0),
            [90.0, 0.0, 0.0, 410.0, 0.0]
        );
    }

    #[test]
    fn closed_chapters_hide_everything_inside_them() {
        let items: Vec<_> = [0, 1, 2, 2, 1, 0]
            .map(|depth| OutlineItem {
                title: String::new(),
                depth,
                destination: None,
            })
            .into();
        let visible =
            |closed: &[usize]| visible_chapters(&items, &closed.iter().copied().collect());
        assert_eq!(visible(&[]), [0, 1, 2, 3, 4, 5]);
        assert_eq!(visible(&[1]), [0, 1, 4, 5]);
        assert_eq!(visible(&[0, 1]), [0, 5]);
        assert_eq!(ancestors(&items, 3), [1, 0]);
        assert!(has_children(&items, 1) && !has_children(&items, 5));
    }

    #[test]
    fn long_context_is_cut_at_whole_letters() {
        assert_eq!(last_letters("abc", 3), "abc");
        assert_eq!(last_letters("a\u{e7}\u{e3}o", 2), "\u{2026}\u{e3}o");
    }
}
