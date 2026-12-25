//! Maps between the document, in points, and one viewer, in physical pixels.

use std::ops::Range;

use eframe::egui::{Pos2, Rect, Vec2, pos2};
use reader_core::PageRect;
use reader_core::layout::{Anchor, Fit, Layout, TileSource};
use reader_core::protocol::TileKey;
use reader_core::workspace::{MAX_ZOOM, MIN_ZOOM, PIXELS_PER_POINT, Zoom};

/// Points kept above a match that is scrolled into view.
const MATCH_MARGIN: f64 = 72.0;
/// Points lost when a position is stored relative to its page.
const ROUNDING: f64 = 0.001;

pub struct View<'a> {
    layout: &'a Layout,
    anchor: Anchor,
    /// Physical pixels per point, rounded like `TileKey::scale_milli`.
    scale: f64,
    zoom: f64,
    width: f64,
    height: f64,
    /// Points from the left edge of the canvas. Negative when it is centered.
    left: f64,
    /// Points from the top of the canvas.
    top: f64,
    pixels_per_point: f32,
}

#[derive(Clone, Copy, Debug)]
pub struct ScrollBar {
    /// From 0 at the start of the document to 1 at its end.
    pub position: f64,
    /// The visible part of the document.
    pub part: f64,
    /// The largest scroll offset in points.
    end: f64,
    /// The offset of the anchor in points.
    offset: f64,
}

impl ScrollBar {
    /// The `ScrollBy` distance to a position from 0 to 1.
    pub fn distance(&self, position: f64) -> f64 {
        position.clamp(0.0, 1.0) * self.end - self.offset
    }
}

/// The start of a window of this size inside `span`.
fn place(wanted: f64, span: &Range<f64>, window: f64, center: bool) -> f64 {
    let free = span.end - span.start - window;
    if free > 0.0 {
        wanted.clamp(span.start, span.start + free)
    } else if center {
        span.start + free / 2.0
    } else {
        span.start
    }
}

impl<'a> View<'a> {
    /// `size` is the viewer size in logical pixels. The layout must have pages.
    pub fn new(
        layout: &'a Layout,
        anchor: Anchor,
        zoom: Zoom,
        size: Vec2,
        pixels_per_point: f32,
    ) -> Self {
        let (width, height) = (
            f64::from(size.x * pixels_per_point),
            f64::from(size.y * pixels_per_point),
        );
        let full = PIXELS_PER_POINT * f64::from(pixels_per_point);
        let fit = |fit| {
            let scale = fit_scale(layout, anchor.page, fit, width, height);
            let scale = scale.clamp(MIN_ZOOM * full, MAX_ZOOM * full);
            // Rounding up would make the page wider than the viewer.
            (scale * 1000.0).floor()
        };
        let scale_milli = match zoom {
            Zoom::Factor(factor) => (factor * full * 1000.0).round(),
            Zoom::FitPage => fit(Fit::Page),
            Zoom::FitWidth => fit(Fit::Width),
        };
        let mut view = Self {
            layout,
            anchor,
            scale: scale_milli.max(1.0) / 1000.0,
            zoom: match zoom {
                Zoom::Factor(factor) => factor,
                _ => scale_milli / 1000.0 / full,
            },
            width,
            height,
            left: 0.0,
            top: 0.0,
            pixels_per_point,
        };
        (view.left, view.top) = view.limit(anchor.x, layout.offset(anchor));
        view
    }

    /// The horizontal range of the current row.
    fn row(&self) -> Range<f64> {
        let row = self
            .layout
            .visible_pages(self.layout.page_top(self.anchor.page), 0.001);
        if row.is_empty() {
            return 0.0..self.layout.width();
        }
        let last = row.end - 1;
        let width = f64::from(self.layout.pages()[last as usize].width);
        self.layout.page_left(row.start)..self.layout.page_left(last) + width
    }

    fn limit(&self, left: f64, top: f64) -> (f64, f64) {
        let continuous = self.layout.mode().is_continuous();
        let band = self.layout.band(self.anchor.page);
        let (window, canvas) = (self.width / self.scale, self.layout.width());
        let row = self.row();
        let left = if !continuous {
            place(left, &row, window, true)
        } else if row.end - row.start <= window && canvas > window {
            // A wider page elsewhere must not cut off a row that fits.
            let (first, last) = ((row.end - window).max(0.0), row.start.min(canvas - window));
            left.clamp(first, last.max(first))
        } else {
            place(left, &(0.0..canvas), window, true)
        };
        let top = place(top, &band, self.height / self.scale, !continuous);
        (left, top)
    }

    /// The current row is not wider than the viewer.
    pub fn row_fits(&self) -> bool {
        let row = self.row();
        row.end - row.start <= self.width / self.scale
    }

    /// The horizontal `ScrollBy` distance that centers a row that fits.
    pub fn center_row(&self) -> f64 {
        let (row, window) = (self.row(), self.width / self.scale);
        if row.end - row.start > window || self.layout.width() <= window {
            return 0.0;
        }
        (row.start + row.end - window) / 2.0 - self.anchor.x
    }

    /// 1.0 is 100%.
    pub fn zoom(&self) -> f64 {
        self.zoom
    }

    pub fn visible_pages(&self) -> Range<u32> {
        let band = self.layout.band(self.anchor.page);
        let top = self.top.max(band.start);
        let bottom = (self.top + self.height / self.scale).min(band.end);
        self.layout.visible_pages(top, bottom - top)
    }

    /// The page corner in physical pixels. Whole pixels keep tiles sharp.
    fn page_origin(&self, page: u32) -> (f64, f64) {
        (
            ((self.layout.page_left(page) - self.left) * self.scale).round(),
            ((self.layout.page_top(page) - self.top) * self.scale).round(),
        )
    }

    /// Logical rectangle of the page, relative to the viewer corner.
    pub fn page_rect(&self, page: u32) -> Rect {
        let size = self.layout.pages()[page as usize];
        self.rect(
            page,
            0.0,
            0.0,
            (f64::from(size.width) * self.scale).ceil(),
            (f64::from(size.height) * self.scale).ceil(),
        )
    }

    /// Logical rectangle of a part of the page, in points after the rotation.
    pub fn part_rect(&self, page: u32, part: PageRect) -> Rect {
        let [left, top, right, bottom] =
            [part.left, part.top, part.right, part.bottom].map(|v| f64::from(v) * self.scale);
        self.rect(page, left, top, right - left, bottom - top)
    }

    /// Logical rectangle of a tile. A tile of another scale is stretched to this one.
    pub fn tile_rect(&self, tile: &TileKey) -> Rect {
        let stretch = self.scale / tile.scale();
        self.rect(
            tile.page,
            f64::from(tile.x) * stretch,
            f64::from(tile.y) * stretch,
            f64::from(tile.width) * stretch,
            f64::from(tile.height) * stretch,
        )
    }

    fn rect(&self, page: u32, x: f64, y: f64, width: f64, height: f64) -> Rect {
        let (left, top) = self.page_origin(page);
        let logical = |x: f64, y: f64| -> Pos2 {
            let ratio = f64::from(self.pixels_per_point);
            pos2((x / ratio) as f32, (y / ratio) as f32)
        };
        Rect::from_min_max(
            logical(left + x, top + y),
            logical(left + x + width, top + y + height),
        )
    }

    /// The page under a logical position, and the point on it after the rotation.
    pub fn page_at(&self, position: Pos2) -> Option<(u32, Pos2)> {
        let page = self
            .visible_pages()
            .find(|page| self.page_rect(*page).contains(position))?;
        let points = f64::from(self.pixels_per_point) / self.scale;
        let offset = position - self.page_rect(page).min;
        Some((page, (offset * points as f32).to_pos2()))
    }

    /// The visible page nearest to a logical position, and the nearest point on it
    /// after the rotation.
    pub fn nearest_page(&self, position: Pos2) -> Option<(u32, Pos2)> {
        let distance = |page: &u32| self.page_rect(*page).distance_sq_to_pos(position);
        let page = self
            .visible_pages()
            .min_by(|a, b| distance(a).total_cmp(&distance(b)))?;
        let points = f64::from(self.pixels_per_point) / self.scale;
        let rect = self.page_rect(page);
        let offset = rect.clamp(position) - rect.min;
        Some((page, (offset * points as f32).to_pos2()))
    }

    pub fn visible_tiles(&self, source: TileSource) -> Vec<TileKey> {
        let pixel = 1.0 / self.scale;
        let mut tiles = Vec::new();
        for page in self.visible_pages() {
            let top = self.top - self.layout.page_top(page);
            let bottom = top + self.height / self.scale;
            let left = self.left - self.layout.page_left(page);
            let right = left + self.width / self.scale;
            tiles.extend(self.layout.tiles(
                source,
                page,
                self.scale,
                left - pixel..right + pixel,
                top - pixel..bottom + pixel,
            ));
        }
        tiles
    }

    /// The `ScrollBy` distance in points for a movement in logical pixels.
    /// It keeps the page inside the viewer. `None` means nothing would move.
    pub fn scroll_by(&self, dx: f64, dy: f64) -> Option<(f64, f64)> {
        let points = f64::from(self.pixels_per_point) / self.scale;
        self.scroll_to(self.left + dx * points, self.top + dy * points)
    }

    fn scroll_to(&self, left: f64, top: f64) -> Option<(f64, f64)> {
        let (left, top) = self.limit(left, top);
        if (left - self.left).abs() < ROUNDING && (top - self.top).abs() < ROUNDING {
            return None;
        }
        let dx = if left == self.left {
            0.0
        } else {
            left - self.anchor.x
        };
        Some((dx, top - self.layout.offset(self.anchor)))
    }

    /// Where the viewer is in the whole document, for a scroll bar. `None` when
    /// there is nothing to scroll.
    pub fn scroll_bar(&self) -> Option<ScrollBar> {
        let window = self.height / self.scale;
        let last = self.layout.pages().len() as u32 - 1;
        // The last row can start later than one window before the end.
        let first_of_last = if self.layout.mode().is_continuous() {
            0.0
        } else {
            self.layout.page_top(last)
        };
        let end = (self.layout.height() - window).max(first_of_last);
        let top = self.top.max(self.layout.band(self.anchor.page).start);
        (end > ROUNDING).then(|| ScrollBar {
            position: (top / end).clamp(0.0, 1.0),
            part: window / (end + window),
            end,
            offset: self.layout.offset(self.anchor),
        })
    }

    /// The `ScrollBy` distance to the end of the scroll range.
    pub fn scroll_to_end(&self) -> Option<(f64, f64)> {
        self.scroll_to(self.left, f64::INFINITY)
    }

    /// The scroll that keeps the canvas point under `position` in place after
    /// the zoom changed from `before` to this view.
    pub fn keep_in_place(&self, before: &View, position: Pos2) -> Option<(f64, f64)> {
        let ratio = f64::from(self.pixels_per_point);
        let shift = ratio / before.scale - ratio / self.scale;
        self.scroll_to(
            before.left + f64::from(position.x) * shift,
            before.top + f64::from(position.y) * shift,
        )
    }

    /// The scroll that shows a part of the page, in points after the rotation.
    /// `None` when it is already visible.
    pub fn reveal(&self, page: u32, part: PageRect) -> Option<(f64, f64)> {
        let (page_left, page_top) = (self.layout.page_left(page), self.layout.page_top(page));
        let (width, height) = (self.width / self.scale, self.height / self.scale);
        let (x0, x1) = (
            page_left + f64::from(part.left),
            page_left + f64::from(part.right),
        );
        let (y0, y1) = (
            page_top + f64::from(part.top),
            page_top + f64::from(part.bottom),
        );
        let left = if x0 >= self.left && x1 <= self.left + width {
            self.left
        } else {
            (x0 + x1 - width) / 2.0
        };
        let top = if y0 >= self.top && y1 <= self.top + height {
            self.top
        } else {
            y0 - MATCH_MARGIN.min(height / 4.0)
        };
        self.scroll_to(left, top)
    }

    pub fn shows(&self, page: u32, part: PageRect) -> bool {
        self.visible_pages().contains(&page) && self.reveal(page, part).is_none()
    }

    /// Whether the scroll range ends here, so moving on needs another page.
    pub fn at_edge(&self, forward: bool) -> bool {
        let far = if forward {
            f64::INFINITY
        } else {
            f64::NEG_INFINITY
        };
        (self.limit(self.left, far).1 - self.top).abs() < ROUNDING
    }
}

/// Continuous modes use one scale for every page, so they fit the largest one.
fn fit_scale(layout: &Layout, page: u32, fit: Fit, width: f64, height: f64) -> f64 {
    if !layout.mode().is_continuous() {
        return layout.fit_scale(page, fit, width, height);
    }
    let by_width = width / layout.width();
    let tallest = layout.pages().iter().map(|page| page.height);
    match fit {
        Fit::Width => by_width,
        Fit::Page => by_width.min(height / f64::from(tallest.fold(1.0, f32::max))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use eframe::egui::vec2;
    use reader_core::layout::PageMode;
    use reader_core::{Colors, DocumentId, PageSize, Revision, Rotation};

    const ZOOM: f64 = 1.0 / PIXELS_PER_POINT;
    const SIZE: Vec2 = vec2(1200.0, 500.0);
    const SOURCE: TileSource = TileSource {
        document: DocumentId(1),
        revision: Revision(1),
        colors: Colors::Original,
    };

    fn layout(mode: PageMode) -> Layout {
        let page = |width, height| PageSize { width, height };
        let pages = [page(600.0, 800.0), page(1000.0, 800.0), page(600.0, 300.0)];
        Layout::new(&pages, mode, Rotation::default())
    }

    fn view(layout: &Layout, anchor: Anchor, zoom: f64, ratio: f32) -> View<'_> {
        View::new(layout, anchor, Zoom::Factor(zoom * ZOOM), SIZE, ratio)
    }

    fn moved(layout: &Layout, anchor: Anchor, (dx, dy): (f64, f64)) -> Anchor {
        layout.anchor_at(anchor.x + dx, layout.offset(anchor) + dy)
    }

    #[test]
    fn pages_are_centered() {
        let layout = layout(PageMode::Continuous);
        let view = view(&layout, Anchor::page_top(0), 1.0, 1.0);
        assert_eq!(view.page_rect(0).center().x, 600.0);
        assert_eq!(view.page_rect(1).center().x, 600.0);
        assert_eq!(view.page_rect(0).size(), vec2(600.0, 800.0));
    }

    #[test]
    fn a_wide_page_scrolls_sideways_and_stops_at_its_edges() {
        let layout = layout(PageMode::Continuous);
        let view = view(&layout, Anchor::page_top(1), 2.0, 1.0);
        assert_eq!(view.page_rect(1).left(), 0.0);
        assert_eq!(view.scroll_by(-10.0, 0.0), None);
        assert_eq!(view.scroll_by(100.0, 0.0), Some((50.0, 0.0)));
        assert_eq!(view.scroll_by(1e9, 0.0), Some((400.0, 0.0)));
    }

    #[test]
    fn a_wide_page_does_not_cut_off_a_narrow_one() {
        let layout = layout(PageMode::Continuous);
        let size = vec2(700.0, 500.0);
        let view = |x| {
            let anchor = Anchor {
                x,
                ..Anchor::page_top(0)
            };
            View::new(&layout, anchor, Zoom::Factor(ZOOM), size, 1.0)
        };
        assert_eq!(view(0.0).page_rect(0).right(), 700.0);
        assert_eq!(view(1000.0).page_rect(0).left(), 0.0);
        let centered = view(view(0.0).center_row());
        assert_eq!(centered.page_rect(0).center().x, 350.0);
    }

    #[test]
    fn scrolling_stops_at_the_document_ends() {
        let layout = layout(PageMode::Continuous);
        let end = layout.height() - 500.0;
        let first = view(&layout, Anchor::page_top(0), 1.0, 1.0);
        assert!(first.at_edge(false) && !first.at_edge(true));
        assert_eq!(first.scroll_by(0.0, -5.0), None);
        assert_eq!(first.scroll_to_end(), Some((0.0, end)));
        // The last page is shorter than the viewer, so its top cannot reach the edge.
        let last = view(&layout, Anchor::page_top(2), 1.0, 1.0);
        assert!(last.at_edge(true));
        assert_eq!(last.page_rect(2).bottom(), 500.0);
        assert_eq!(last.scroll_by(0.0, 5.0), None);
        let (_, dy) = last.scroll_by(0.0, -10.0).unwrap();
        assert_eq!(layout.page_top(2) + dy, end - 10.0);
    }

    #[test]
    fn a_single_page_scrolls_only_inside_itself() {
        let layout = layout(PageMode::Single);
        let view = view(&layout, Anchor::page_top(0), 1.0, 1.0);
        assert_eq!(view.visible_pages(), 0..1);
        assert_eq!(view.page_rect(0).center().x, 600.0);
        assert_eq!(view.scroll_by(0.0, 1e9), Some((0.0, 300.0)));
        // A short page is centered and fits, so both edges are reached.
        let short = super::View::new(&layout, Anchor::page_top(2), Zoom::Factor(ZOOM), SIZE, 1.0);
        assert_eq!(short.page_rect(2).center(), pos2(600.0, 250.0));
        assert!(short.at_edge(true) && short.at_edge(false));
    }

    #[test]
    fn fits_follow_the_page_mode() {
        let fit = |mode, page, zoom, size| {
            let layout = layout(mode);
            let view = View::new(&layout, Anchor::page_top(page), zoom, size, 1.0);
            view.page_rect(page).size()
        };
        let size = vec2(500.0, 1000.0);
        let single = PageMode::Single;
        assert_eq!(fit(single, 0, Zoom::FitWidth, size).x, 500.0);
        assert_eq!(fit(single, 1, Zoom::FitWidth, size).x, 500.0);
        assert_eq!(fit(single, 0, Zoom::FitPage, vec2(900.0, 400.0)).y, 400.0);
        // Page 1 is narrower than the widest page.
        let continuous = PageMode::Continuous;
        assert_eq!(fit(continuous, 0, Zoom::FitWidth, size).x, 300.0);
        assert_eq!(fit(continuous, 1, Zoom::FitWidth, size).x, 500.0);
    }

    #[test]
    fn zooming_keeps_the_point_under_the_pointer() {
        for mode in [PageMode::Continuous, PageMode::Single] {
            let layout = layout(mode);
            let anchor = Anchor {
                page: 1,
                x: 0.0,
                y: 200.0,
            };
            let pointer = pos2(700.0, 150.0);
            let before = view(&layout, anchor, 2.0, 1.5);
            let after = view(&layout, anchor, 3.0, 1.5);
            let scroll = after.keep_in_place(&before, pointer).unwrap();
            let after = view(&layout, moved(&layout, anchor, scroll), 3.0, 1.5);
            let (page, point) = before.page_at(pointer).unwrap();
            let (new_page, new_point) = after.page_at(pointer).unwrap();
            assert_eq!(page, new_page);
            assert!((point - new_point).length() < 1.0, "{point} {new_point}");
        }
    }

    #[test]
    fn a_match_is_scrolled_into_view_only_when_hidden() {
        let layout = layout(PageMode::Continuous);
        let part = |left, top| PageRect {
            left,
            top,
            right: left + 30.0,
            bottom: top + 10.0,
        };
        let start = Anchor::page_top(1);
        let shown = view(&layout, start, 2.0, 1.0);
        assert!(shown.shows(1, part(10.0, 10.0)));
        assert!(!shown.shows(1, part(900.0, 10.0)));
        let hidden = part(900.0, 600.0);
        let scroll = shown.reveal(1, hidden).unwrap();
        let after = view(&layout, moved(&layout, start, scroll), 2.0, 1.0);
        assert!(after.shows(1, hidden));
    }

    #[test]
    fn tiles_cover_the_viewer_at_the_physical_scale() {
        let layout = layout(PageMode::Continuous);
        let view = view(&layout, Anchor::page_top(1), 2.0, 1.5);
        let tiles = view.visible_tiles(SOURCE);
        assert!(tiles.iter().all(|t| t.scale_milli == 3000 && t.page == 1));
        // 1800 by 750 physical pixels need 4 by 2 tiles of 512.
        assert_eq!(tiles.len(), 8);
        let covered = tiles
            .iter()
            .fold(Rect::NOTHING, |all, tile| all.union(view.tile_rect(tile)));
        assert!(covered.contains_rect(Rect::from_min_size(Pos2::ZERO, SIZE)));
    }

    #[test]
    fn a_tile_of_another_scale_keeps_its_place_on_the_page() {
        let layout = layout(PageMode::Continuous);
        let small = view(&layout, Anchor::page_top(0), 1.0, 1.0);
        let large = view(&layout, Anchor::page_top(0), 2.0, 1.0);
        let tile = small.visible_tiles(SOURCE)[1];
        let place = |view: &View| {
            let page = view.page_rect(0);
            (view.tile_rect(&tile).min - page.min) / page.width()
        };
        assert_eq!(place(&small), place(&large));
    }
}
