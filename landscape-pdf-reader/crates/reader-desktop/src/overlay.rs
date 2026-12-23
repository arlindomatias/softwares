//! Annotations on the page: how they look and which one is under the pointer.

use eframe::egui::{self, Color32, Pos2, Rect, Stroke, StrokeKind, Vec2, pos2, vec2};
use reader_core::annotations::{Annotation, AnnotationId, Ink, Kind};
use reader_core::{Colors, PageRect, PageSize, Rotation, ViewerId};

use crate::state::State;
use crate::view::View;

/// Logical pixels of the mark of a point note, at every zoom.
const ICON: f32 = 18.0;
/// The thinnest line, in logical pixels.
const THIN: f32 = 1.5;
/// Logical pixels around an annotation where a click still counts.
const REACH: f32 = 2.0;

pub const INKS: [(Ink, &str); 5] = [
    (Ink::Yellow, "Yellow"),
    (Ink::Green, "Green"),
    (Ink::Blue, "Blue"),
    (Ink::Pink, "Pink"),
    (Ink::Orange, "Orange"),
];

pub fn color(ink: Ink) -> Color32 {
    match ink {
        Ink::Yellow => Color32::from_rgb(255, 214, 0),
        Ink::Green => Color32::from_rgb(80, 200, 90),
        Ink::Blue => Color32::from_rgb(80, 160, 255),
        Ink::Pink => Color32::from_rgb(255, 100, 160),
        Ink::Orange => Color32::from_rgb(255, 145, 30),
    }
}

/// The color of a line. Paper needs a darker one than a dark page.
pub fn line_color(ink: Ink, dark: bool) -> Color32 {
    let color = color(ink);
    if dark {
        return color;
    }
    let shade = |channel: u8| (f32::from(channel) * 0.72) as u8;
    Color32::from_rgb(shade(color.r()), shade(color.g()), shade(color.b()))
}

/// A page on the screen, to place its annotations.
struct Place<'a> {
    view: &'a View<'a>,
    page: u32,
    rotation: Rotation,
    size: PageSize,
}

impl Place<'_> {
    fn rect(&self, rect: PageRect) -> Rect {
        let turned = self.rotation.rect(rect, self.size);
        self.view.part_rect(self.page, turned)
    }

    /// The line under or through marked text. It turns with the page.
    fn line(&self, rect: PageRect, kind: Kind) -> Rect {
        let height = rect.bottom - rect.top;
        let half = height * 0.04;
        let y = match kind {
            Kind::StrikeOut => rect.top + height * 0.55,
            _ => rect.bottom + half,
        };
        let line = self.rect(PageRect {
            top: y - half,
            bottom: y + half,
            ..rect
        });
        let missing = vec2(THIN - line.width(), THIN - line.height()).max(Vec2::ZERO);
        line.expand2(missing / 2.0)
    }

    /// The mark of a point note. All of it is on the page.
    fn icon(&self, rect: PageRect) -> Rect {
        let icon = Rect::from_center_size(self.rect(rect).min, Vec2::splat(ICON));
        let page = self.view.page_rect(self.page);
        let inside = (page.min - icon.min).max(Vec2::ZERO) + (page.max - icon.max).min(Vec2::ZERO);
        icon.translate(inside)
    }

    /// Where a click chooses the annotation.
    fn areas(&self, annotation: &Annotation) -> impl Iterator<Item = Rect> {
        annotation.rects.iter().map(|rect| match annotation.kind {
            Kind::Point => self.icon(*rect),
            _ => self.rect(*rect),
        })
    }
}

/// The annotation under a position. Points are on top, then the smallest one.
pub fn at(state: &State, viewer: ViewerId, position: Pos2) -> Option<AnnotationId> {
    let (subtab, document) = state.workspace.view(viewer)?;
    let view = state.view(viewer)?;
    let (page, _) = view.page_at(position)?;
    let place = Place {
        view: &view,
        page,
        rotation: subtab.layout.rotation(),
        size: *document.pages.get(page as usize)?,
    };
    let annotations = document.annotations.as_ref()?;
    let on_page = state.notes.get(&subtab.document)?.on_page(page).iter();
    let found = on_page
        .filter_map(|(_, id)| annotations.get(*id))
        .filter(|a| {
            let mut areas = place.areas(a);
            areas.any(|area| area.expand(REACH).contains(position))
        });
    let size = |a: &Annotation| match a.kind {
        Kind::Point => 0.0,
        _ => place.areas(a).map(|area| area.area()).sum(),
    };
    found
        .min_by(|a, b| size(a).total_cmp(&size(b)))
        .map(|a| a.id)
}

/// Draws the annotations of the visible pages.
pub fn draw(ui: &egui::Ui, state: &State, viewer: ViewerId, area: Rect) {
    let (Some((subtab, document)), Some(view)) = (state.workspace.view(viewer), state.view(viewer))
    else {
        return;
    };
    let (Some(annotations), Some(notes)) =
        (&document.annotations, state.notes.get(&subtab.document))
    else {
        return;
    };
    let dark = state.colors() == Colors::Night;
    let offset = area.min.to_vec2();
    for page in view.visible_pages() {
        let on_page = notes.on_page(page);
        let (false, Some(size)) = (on_page.is_empty(), document.pages.get(page as usize)) else {
            continue;
        };
        let place = Place {
            view: &view,
            page,
            rotation: subtab.layout.rotation(),
            size: *size,
        };
        // Notes of another version of the file can be larger than the page.
        let clip = view.page_rect(page).translate(offset).intersect(area);
        let painter = ui.painter().with_clip_rect(clip);
        let shown = |rect: &Rect| rect.intersects(clip);
        let of = |wanted: fn(Kind) -> bool| {
            let all = on_page.iter().filter_map(|(_, id)| annotations.get(*id));
            all.filter(move |a| wanted(a.kind))
        };
        for a in of(|kind| kind == Kind::Highlight) {
            // A dark page keeps its light letters readable under less color.
            let fill = color(a.ink).gamma_multiply(if dark { 0.38 } else { 0.42 });
            let rects = a.rects.iter().map(|r| place.rect(*r).translate(offset));
            for rect in rects.filter(shown) {
                painter.rect_filled(rect, 1.0, fill);
            }
        }
        for a in of(|kind| matches!(kind, Kind::Underline | Kind::StrikeOut)) {
            let color = line_color(a.ink, dark);
            let rects = a.rects.iter().map(|r| place.line(*r, a.kind));
            for rect in rects.map(|r| r.translate(offset)).filter(shown) {
                painter.rect_filled(rect, 0.0, color);
            }
        }
        for a in of(|kind| kind == Kind::Point) {
            for rect in place.areas(a).map(|r| r.translate(offset)).filter(shown) {
                icon(&painter, rect, color(a.ink));
            }
        }
        let chosen = state.chosen.filter(|(id, _)| *id == subtab.document);
        let chosen = chosen.and_then(|(_, id)| annotations.get(id));
        if let Some(chosen) = chosen.filter(|a| a.page == page) {
            let color = if dark {
                Color32::from_rgb(130, 190, 255)
            } else {
                Color32::from_rgb(0, 90, 200)
            };
            for rect in place.areas(chosen) {
                let rect = rect.translate(offset).expand(REACH);
                painter.rect_stroke(rect, 2.0, Stroke::new(1.5, color), StrokeKind::Inside);
            }
        }
    }
}

/// A small sheet with three lines of writing.
fn icon(painter: &egui::Painter, rect: Rect, color: Color32) {
    let edge = Stroke::new(1.0, Color32::from_gray(50));
    let sheet = rect.shrink(1.0);
    painter.rect(sheet, 3.0, color, edge, StrokeKind::Inside);
    for line in 1..4 {
        let y = sheet.top() + sheet.height() * line as f32 / 4.0;
        let points = [pos2(sheet.left() + 4.0, y), pos2(sheet.right() - 4.0, y)];
        painter.line_segment(points, edge);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use reader_core::layout::{Anchor, Layout, PageMode};
    use reader_core::workspace::Zoom;

    #[test]
    fn lines_follow_the_text_on_turned_pages() {
        let size = PageSize {
            width: 600.0,
            height: 800.0,
        };
        let text = PageRect {
            left: 100.0,
            top: 200.0,
            right: 300.0,
            bottom: 210.0,
        };
        for turns in 0..4 {
            let rotation = Rotation::new(turns);
            let layout = Layout::new(&[size], PageMode::Single, rotation);
            let window = vec2(900.0, 900.0);
            let zoom = Zoom::Factor(0.75);
            let view = View::new(&layout, Anchor::page_top(0), zoom, window, 1.0);
            let place = Place {
                view: &view,
                page: 0,
                rotation,
                size,
            };
            let line = place.line(text, Kind::Underline);
            let strike = place.line(text, Kind::StrikeOut);
            let text = place.rect(text);
            assert!((strike.center() - text.center()).length() < 1.0);
            let below = line.center() - text.center();
            let expected = [
                vec2(0.0, 1.0),
                vec2(-1.0, 0.0),
                vec2(0.0, -1.0),
                vec2(1.0, 0.0),
            ][usize::from(turns)];
            assert!((below.normalized() - expected).length() < 0.01, "{turns}");
            assert!((line.size().max_elem() - 200.0).abs() < 1.0);
            assert!(line.size().min_elem() >= THIN - 0.01);

            // The mark of a point stays whole in a corner of the page.
            let corner = PageRect {
                left: 0.0,
                top: 0.0,
                right: 0.0,
                bottom: 0.0,
            };
            assert!(view.page_rect(0).contains_rect(place.icon(corner)));
        }
    }
}
