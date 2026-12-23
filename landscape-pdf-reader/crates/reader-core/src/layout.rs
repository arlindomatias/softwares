//! Continuous vertical layout, in points. The document origin is the top left
//! corner of the first page. Pages are left aligned here. The viewer centers them.

use std::ops::Range;

use crate::protocol::TileKey;
use crate::{DocumentId, PageSize, Revision};

pub const PAGE_GAP: f64 = 8.0;
pub const TILE_SIZE: u32 = 512;

/// A page-relative position. It survives zoom changes and window resizing.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Anchor {
    pub page: u32,
    /// Points from the left edge of the widest page. It does not change when
    /// scrolling moves to a page of another width.
    pub x: f64,
    /// Points from the top of the page.
    pub y: f64,
}

impl Anchor {
    pub fn page_top(page: u32) -> Self {
        Self {
            page,
            x: 0.0,
            y: 0.0,
        }
    }
}

#[derive(Clone, Debug)]
pub struct Layout {
    pages: Vec<PageSize>,
    tops: Vec<f64>,
    width: f64,
}

impl Layout {
    pub fn new(pages: Vec<PageSize>) -> Self {
        let mut top = 0.0;
        let tops = pages
            .iter()
            .map(|page| {
                let current = top;
                top += f64::from(page.height) + PAGE_GAP;
                current
            })
            .collect();
        let width = (pages.iter()).fold(0.0, |width, p| f64::from(p.width).max(width));
        Self { pages, tops, width }
    }

    pub fn pages(&self) -> &[PageSize] {
        &self.pages
    }

    pub fn page_top(&self, page: u32) -> f64 {
        self.tops[page as usize]
    }

    /// Width of the widest page.
    pub fn width(&self) -> f64 {
        self.width
    }

    pub fn height(&self) -> f64 {
        match (self.tops.last(), self.pages.last()) {
            (Some(top), Some(page)) => top + f64::from(page.height),
            _ => 0.0,
        }
    }

    pub fn offset(&self, anchor: Anchor) -> f64 {
        self.page_top(anchor.page) + anchor.y
    }

    /// The anchor for a vertical document offset, limited to the document.
    /// An offset inside a gap belongs to the page above it.
    pub fn anchor_at(&self, x: f64, offset: f64) -> Anchor {
        let offset = offset.clamp(0.0, self.height());
        let page = self
            .tops
            .partition_point(|top| *top <= offset)
            .saturating_sub(1);
        Anchor {
            page: page as u32,
            x,
            y: offset - self.tops.get(page).copied().unwrap_or(0.0),
        }
    }

    /// Pages that intersect the band from `top` to `top + height`.
    pub fn visible_pages(&self, top: f64, height: f64) -> Range<u32> {
        let bottom = top + height;
        let first = self
            .tops
            .iter()
            .zip(&self.pages)
            .position(|(t, p)| t + f64::from(p.height) > top)
            .unwrap_or(self.pages.len());
        let last = self.tops.partition_point(|t| *t < bottom).max(first);
        first as u32..last as u32
    }

    /// Tiles that cover part of `page`. The ranges are in points from the top
    /// left corner of the page.
    pub fn tiles(
        &self,
        document: DocumentId,
        revision: Revision,
        page: u32,
        scale: f64,
        x_range: Range<f64>,
        y_range: Range<f64>,
    ) -> Vec<TileKey> {
        let scale_milli = (scale * 1000.0).round().max(1.0) as u32;
        let scale = f64::from(scale_milli) / 1000.0;
        let size = self.pages[page as usize];
        let width = (f64::from(size.width) * scale).ceil() as u32;
        let height = (f64::from(size.height) * scale).ceil() as u32;
        let steps = |range: Range<f64>, limit: u32| {
            let first = (range.start * scale).max(0.0) as u32 / TILE_SIZE;
            let end = ((range.end * scale).ceil().max(0.0) as u32).min(limit);
            (first * TILE_SIZE..end).step_by(TILE_SIZE as usize)
        };
        let mut tiles = Vec::new();
        for y in steps(y_range, height) {
            for x in steps(x_range.clone(), width) {
                tiles.push(TileKey {
                    document,
                    revision,
                    page,
                    scale_milli,
                    x,
                    y,
                    width: TILE_SIZE.min(width - x),
                    height: TILE_SIZE.min(height - y),
                });
            }
        }
        tiles
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn layout() -> Layout {
        Layout::new(vec![
            PageSize {
                width: 600.0,
                height: 800.0
            };
            3
        ])
    }

    #[test]
    fn anchor_and_offset_are_inverse() {
        let layout = layout();
        for offset in [0.0, 10.5, 799.0, 808.0, 1200.25, layout.height()] {
            assert_eq!(layout.offset(layout.anchor_at(0.0, offset)), offset);
        }
        assert_eq!(layout.anchor_at(0.0, 808.0), Anchor::page_top(1));
    }

    #[test]
    fn anchor_is_limited_to_the_document() {
        let layout = layout();
        assert_eq!(layout.anchor_at(0.0, -50.0), Anchor::page_top(0));
        assert_eq!(layout.anchor_at(0.0, 1e9).page, 2);
    }

    #[test]
    fn visible_pages_follow_the_band() {
        let layout = layout();
        assert_eq!(layout.visible_pages(0.0, 800.0), 0..1);
        assert_eq!(layout.visible_pages(790.0, 100.0), 0..2);
        assert_eq!(layout.visible_pages(801.0, 2.0), 1..1);
        assert_eq!(layout.visible_pages(1e6, 100.0), 3..3);
    }

    #[test]
    fn tiles_cover_the_page_without_overlap() {
        let tiles = layout().tiles(DocumentId(1), Revision(1), 0, 1.5, 0.0..600.0, 0.0..800.0);
        let area: u32 = tiles.iter().map(|t| t.width * t.height).sum();
        assert_eq!(area, 900 * 1200);
    }

    #[test]
    fn tiles_are_limited_to_the_band() {
        let tiles = layout().tiles(DocumentId(1), Revision(1), 0, 1.0, 0.0..600.0, 520.0..530.0);
        assert!(tiles.iter().all(|t| t.y == 512));
        assert_eq!(tiles.len(), 2);
    }

    #[test]
    fn a_huge_page_yields_only_the_tiles_in_the_ranges() {
        let layout = Layout::new(vec![PageSize {
            width: 1e8,
            height: 1e8,
        }]);
        let tiles = layout.tiles(
            DocumentId(1),
            Revision(1),
            0,
            20.0,
            5000.0..5010.0,
            0.0..10.0,
        );
        assert_eq!(tiles.len(), 1);
        assert_eq!(tiles[0].x, 100_000 / TILE_SIZE * TILE_SIZE);
    }
}
