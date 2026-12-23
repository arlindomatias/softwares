//! Maps between the document, in points, and one viewer, in physical pixels.

use eframe::egui::{Pos2, Rect, Vec2, pos2};
use reader_core::layout::{Anchor, Layout};
use reader_core::protocol::TileKey;
use reader_core::workspace::PIXELS_PER_POINT;
use reader_core::{DocumentId, Revision};

pub struct View<'a> {
    layout: &'a Layout,
    anchor: Anchor,
    /// Physical pixels per point, rounded like `TileKey::scale_milli`.
    scale: f64,
    width: f64,
    height: f64,
    /// Points from the left edge of the widest page.
    left: f64,
    /// Points from the top of the document.
    top: f64,
    pixels_per_point: f32,
}

impl<'a> View<'a> {
    /// `size` is the viewer size in logical pixels. The layout must have pages.
    pub fn new(
        layout: &'a Layout,
        anchor: Anchor,
        zoom: f64,
        size: Vec2,
        pixels_per_point: f32,
    ) -> Self {
        let scale = zoom * PIXELS_PER_POINT * f64::from(pixels_per_point);
        let mut view = Self {
            layout,
            anchor,
            scale: (scale * 1000.0).round().max(1.0) / 1000.0,
            width: f64::from(size.x * pixels_per_point),
            height: f64::from(size.y * pixels_per_point),
            left: 0.0,
            top: 0.0,
            pixels_per_point,
        };
        view.left = anchor.x.clamp(0.0, view.max_left());
        view.top = layout.offset(anchor).clamp(0.0, view.max_top());
        view
    }

    fn canvas_width(&self) -> f64 {
        let widths = self.layout.pages().iter().map(|p| f64::from(p.width));
        widths.fold(0.0, f64::max)
    }

    fn max_left(&self) -> f64 {
        (self.canvas_width() - self.width / self.scale).max(0.0)
    }

    fn max_top(&self) -> f64 {
        (self.layout.height() - self.height / self.scale).max(0.0)
    }

    pub fn visible_pages(&self) -> std::ops::Range<u32> {
        self.layout
            .visible_pages(self.top, self.height / self.scale)
    }

    /// The page corner in physical pixels. Whole pixels keep tiles sharp.
    fn page_origin(&self, page: u32) -> (f64, f64) {
        let canvas = self.canvas_width() * self.scale;
        let canvas_x = if canvas <= self.width {
            (self.width - canvas) / 2.0
        } else {
            -self.left * self.scale
        };
        let page_width = f64::from(self.layout.pages()[page as usize].width) * self.scale;
        (
            (canvas_x + (canvas - page_width) / 2.0).round(),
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

    pub fn visible_tiles(&self, document: DocumentId, revision: Revision) -> Vec<TileKey> {
        let pixel = 1.0 / self.scale;
        let mut tiles = Vec::new();
        for page in self.visible_pages() {
            let top = self.top - self.layout.page_top(page);
            let bottom = top + self.height / self.scale;
            let origin = self.page_origin(page).0;
            tiles.extend(
                self.layout
                    .tiles(
                        document,
                        revision,
                        page,
                        self.scale,
                        top - pixel,
                        bottom + pixel,
                    )
                    .into_iter()
                    .filter(|tile| {
                        let left = origin + f64::from(tile.x);
                        left < self.width && left + f64::from(tile.width) > 0.0
                    }),
            );
        }
        tiles
    }

    /// The `ScrollBy` distance in points for a movement in logical pixels.
    /// It keeps the page inside the viewer. `None` means nothing would move.
    pub fn scroll_by(&self, dx: f64, dy: f64) -> Option<(f64, f64)> {
        let points = f64::from(self.pixels_per_point) / self.scale;
        let left = (self.left + dx * points).clamp(0.0, self.max_left());
        let top = (self.top + dy * points).clamp(0.0, self.max_top());
        if left == self.left && top == self.top {
            return None;
        }
        Some((left - self.anchor.x, top - self.layout.offset(self.anchor)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use eframe::egui::vec2;
    use reader_core::PageSize;

    const ZOOM: f64 = 1.0 / PIXELS_PER_POINT;

    fn layout() -> Layout {
        let page = |width, height| PageSize { width, height };
        Layout::new(vec![
            page(600.0, 800.0),
            page(1000.0, 800.0),
            page(600.0, 300.0),
        ])
    }

    fn view(layout: &Layout, anchor: Anchor, zoom: f64, ratio: f32) -> View<'_> {
        View::new(layout, anchor, zoom * ZOOM, vec2(1200.0, 500.0), ratio)
    }

    #[test]
    fn pages_are_centered() {
        let layout = layout();
        let view = view(&layout, Anchor::page_top(0), 1.0, 1.0);
        assert_eq!(view.page_rect(0).center().x, 600.0);
        assert_eq!(view.page_rect(1).center().x, 600.0);
        assert_eq!(view.page_rect(0).size(), vec2(600.0, 800.0));
    }

    #[test]
    fn a_wide_page_scrolls_sideways_and_stops_at_its_edges() {
        let layout = layout();
        let view = view(&layout, Anchor::page_top(1), 2.0, 1.0);
        assert_eq!(view.page_rect(1).left(), 0.0);
        assert_eq!(view.scroll_by(-10.0, 0.0), None);
        assert_eq!(view.scroll_by(100.0, 0.0), Some((50.0, 0.0)));
        assert_eq!(view.scroll_by(1e9, 0.0), Some((400.0, 0.0)));
    }

    #[test]
    fn scrolling_stops_at_the_document_ends() {
        let layout = layout();
        let end = layout.height() - 500.0;
        let first = view(&layout, Anchor::page_top(0), 1.0, 1.0);
        assert_eq!(first.scroll_by(0.0, -5.0), None);
        assert_eq!(first.scroll_by(0.0, f64::INFINITY), Some((0.0, end)));
        // The last page is shorter than the viewer, so its top cannot reach the edge.
        let last = view(&layout, Anchor::page_top(2), 1.0, 1.0);
        assert_eq!(last.page_rect(2).bottom(), 500.0);
        assert_eq!(last.scroll_by(0.0, 5.0), None);
        let (_, dy) = last.scroll_by(0.0, -10.0).unwrap();
        assert_eq!(layout.page_top(2) + dy, end - 10.0);
    }

    #[test]
    fn tiles_cover_the_viewer_at_the_physical_scale() {
        let layout = layout();
        let view = view(&layout, Anchor::page_top(1), 2.0, 1.5);
        let tiles = view.visible_tiles(DocumentId(1), Revision(1));
        assert!(tiles.iter().all(|t| t.scale_milli == 3000 && t.page == 1));
        // 1800 by 750 physical pixels need 4 by 2 tiles of 512.
        assert_eq!(tiles.len(), 8);
        let covered = tiles
            .iter()
            .fold(Rect::NOTHING, |all, tile| all.union(view.tile_rect(tile)));
        assert!(covered.contains_rect(Rect::from_min_size(Pos2::ZERO, vec2(1200.0, 500.0))));
    }

    #[test]
    fn a_tile_of_another_scale_keeps_its_place_on_the_page() {
        let layout = layout();
        let small = view(&layout, Anchor::page_top(0), 1.0, 1.0);
        let large = view(&layout, Anchor::page_top(0), 2.0, 1.0);
        let tile = small.visible_tiles(DocumentId(1), Revision(1))[1];
        let place = |view: &View| {
            let page = view.page_rect(0);
            (view.tile_rect(&tile).min - page.min) / page.width()
        };
        assert_eq!(place(&small), place(&large));
    }
}
