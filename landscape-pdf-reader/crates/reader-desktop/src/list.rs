//! A long list of one-line rows. Only the rows on screen are built.
//!
//! Tab stops once in the list. The arrow keys, Home and End move inside it, and
//! Left and Right close and open a row.

use eframe::egui::text::LayoutJob;
use eframe::egui::{
    self, EventFilter, Id, Key, Modifiers, Popup, Rect, Response, Role, ScrollArea, Sense,
    TextStyle, WidgetInfo, pos2, vec2,
};

const INDENT: f32 = 14.0;
/// Space for the triangle that opens a row.
const TRIANGLE: f32 = 16.0;

#[derive(Default)]
pub struct Row {
    pub text: LayoutJob,
    /// For screen readers.
    pub name: String,
    pub depth: u32,
    /// Whether the rows below it are shown. `None` for a row without any.
    pub open: Option<bool>,
    pub selected: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Event {
    Click,
    /// Open or close the row.
    Toggle,
}

/// Fills the context menu of one row.
type Menu<'a> = &'a mut dyn FnMut(&mut egui::Ui, usize);

/// Shows the rows. `reveal` scrolls one of them into view.
pub fn show(
    ui: &mut egui::Ui,
    salt: &str,
    count: usize,
    reveal: Option<usize>,
    triangles: bool,
    row: impl Fn(&egui::Ui, usize) -> Row,
    mut menu: Option<Menu>,
) -> Option<(usize, Event)> {
    let id = ui.make_persistent_id(salt);
    let height = ui.text_style_height(&TextStyle::Body) + 6.0;
    let mut event = None;
    ui.spacing_mut().item_spacing.y = 0.0;
    let area = ScrollArea::vertical().id_salt(salt);
    // Without animation a row that gets the focus exists in the next frame.
    let area = area.auto_shrink(false).animated(false);
    area.show_rows(ui, height, count, |ui, rows| {
        let left = ui.max_rect().x_range();
        let top = ui.max_rect().top() - rows.start as f32 * height;
        let rect_of = |index: usize| {
            let y = top + index as f32 * height;
            Rect::from_x_y_ranges(left, y..=y + height)
        };
        if let Some(index) = reveal.filter(|index| *index < count) {
            ui.scroll_to_rect(rect_of(index).expand2(vec2(0.0, height)), None);
        }
        // The row that Tab stops at.
        let shown = |index: &usize| {
            rows.contains(index) && ui.clip_rect().contains(rect_of(*index).center())
        };
        let stored: Option<usize> = ui.data(|data| data.get_temp(id));
        let stop = stored
            .filter(shown)
            .or_else(|| rows.clone().find(shown))
            .unwrap_or(rows.start);
        for index in rows.clone() {
            let row = row(ui, index);
            let row_id = id.with(index);
            let focused = ui.memory(|memory| memory.has_focus(row_id));
            let mut sense = Sense::CLICK;
            if index == stop || focused {
                sense |= Sense::FOCUSABLE;
            }
            let rect = rect_of(index);
            let response = ui.interact(rect, row_id, sense);
            response.widget_info(|| {
                WidgetInfo::selected(Role::ListBoxOption, true, row.selected, &row.name)
            });
            let indent = row.depth as f32 * INDENT;
            let toggled = paint(ui, &response, &row, rect, indent, triangles);
            if toggled {
                event = Some((index, Event::Toggle));
            } else if response.clicked() {
                event = Some((index, Event::Click));
            }
            if response.clicked() {
                ui.data_mut(|data| data.insert_temp(id, index));
            }
            if let Some(menu) = &mut menu {
                context_menu(&response, |ui| menu(ui, index));
            }
            if !focused {
                continue;
            }
            let pressed = |key| ui.input_mut(|i| i.consume_key(Modifiers::NONE, key));
            if row.open == Some(true) && pressed(Key::ArrowLeft)
                || row.open == Some(false) && pressed(Key::ArrowRight)
            {
                event = Some((index, Event::Toggle));
            }
            if let Some(next) = move_focus(ui, id, index, count, 1) {
                ui.scroll_to_rect(rect_of(next), None);
            }
        }
    });
    event
}

/// Moves the focus from item `index` of a list or grid with the arrow keys. The
/// items have the IDs `id.with(index)`. Returns the new item, to scroll to it.
pub fn move_focus(
    ui: &egui::Ui,
    id: Id,
    index: usize,
    count: usize,
    columns: usize,
) -> Option<usize> {
    let filter = EventFilter {
        horizontal_arrows: true,
        vertical_arrows: true,
        ..Default::default()
    };
    ui.memory_mut(|memory| memory.set_focus_lock_filter(id.with(index), filter));
    let pressed = |key| ui.input_mut(|i| i.consume_key(Modifiers::NONE, key));
    let next = if pressed(Key::ArrowDown) {
        index + columns
    } else if pressed(Key::ArrowUp) {
        index.saturating_sub(columns)
    } else if columns > 1 && pressed(Key::ArrowRight) {
        index + 1
    } else if columns > 1 && pressed(Key::ArrowLeft) {
        index.saturating_sub(1)
    } else if pressed(Key::Home) {
        0
    } else if pressed(Key::End) {
        count
    } else {
        return None;
    };
    let next = next.min(count - 1);
    ui.data_mut(|data| data.insert_temp(id, next));
    ui.memory_mut(|memory| memory.request_focus(id.with(next)));
    Some(next)
}

/// Draws a row. Returns whether its triangle was clicked.
fn paint(
    ui: &egui::Ui,
    response: &Response,
    row: &Row,
    rect: Rect,
    indent: f32,
    triangles: bool,
) -> bool {
    let visuals = ui.style().interact_selectable(response, row.selected);
    let emphasized = row.selected || response.hovered() || response.has_focus();
    if emphasized {
        let fill = visuals.weak_bg_fill;
        ui.painter()
            .rect(rect, 3.0, fill, visuals.bg_stroke, egui::StrokeKind::Inside);
    }
    let mut x = rect.left() + 6.0 + indent;
    let mut toggled = false;
    if triangles {
        if let Some(open) = row.open {
            let area = Rect::from_min_size(pos2(x, rect.top()), vec2(TRIANGLE, rect.height()));
            triangle(ui, area, open, visuals.text_color());
            toggled = response.clicked()
                && (response.interact_pointer_pos()).is_some_and(|p| p.x < area.right());
        }
        x += TRIANGLE;
    }
    let mut job = row.text.clone();
    job.wrap = egui::text::TextWrapping::truncate_at_width(rect.right() - x - 4.0);
    let galley = ui.fonts_mut(|fonts| fonts.layout_job(job));
    let y = rect.center().y - galley.size().y / 2.0;
    ui.painter()
        .galley(pos2(x, y), galley, visuals.text_color());
    toggled
}

pub fn triangle(ui: &egui::Ui, area: Rect, open: bool, color: egui::Color32) {
    let center = area.center();
    let points = if open {
        [vec2(-4.0, -2.0), vec2(4.0, -2.0), vec2(0.0, 3.0)]
    } else {
        [vec2(-2.0, -4.0), vec2(3.0, 0.0), vec2(-2.0, 4.0)]
    };
    let points = points.map(|offset| center + offset).to_vec();
    ui.painter().add(egui::Shape::convex_polygon(
        points,
        color,
        egui::Stroke::NONE,
    ));
}

/// A context menu that also opens with Shift+F10 on the focused widget.
pub fn context_menu(response: &Response, contents: impl FnOnce(&mut egui::Ui)) {
    let ctx = &response.ctx;
    let popup: Id = Popup::default_response_id(response);
    let key = response.has_focus() && ctx.input_mut(|i| i.consume_key(Modifiers::SHIFT, Key::F10));
    if key {
        Popup::open_id(ctx, popup);
    }
    let mut menu = Popup::context_menu(response);
    if Popup::position_of_id(ctx, popup).is_none() && !response.secondary_clicked() {
        // It was not opened with the pointer.
        menu = menu.anchor(response);
    }
    menu.show(contents);
}
