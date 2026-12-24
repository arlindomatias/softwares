//! Page positions for each page mode, in points. The origin is the top left
//! corner of the canvas. The canvas is as wide as the widest row, and rows are
//! centered on it. Pages are already rotated here.

use std::ops::Range;

use serde::{Deserialize, Serialize};

use crate::protocol::TileKey;
use crate::{Colors, DocumentId, PageSize, Revision, Rotation};

pub const PAGE_GAP: f64 = 8.0;
pub const TILE_SIZE: u32 = 512;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum PageMode {
    Single,
    #[default]
    Continuous,
    /// Pages 1 and 2 are side by side, then 3 and 4.
    Facing,
    ContinuousFacing,
}

impl PageMode {
    pub fn is_continuous(self) -> bool {
        matches!(self, Self::Continuous | Self::ContinuousFacing)
    }

    fn pages_per_row(self) -> usize {
        match self {
            Self::Single | Self::Continuous => 1,
            Self::Facing | Self::ContinuousFacing => 2,
        }
    }
}

/// A page-relative position. It survives zoom changes and window resizing.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct Anchor {
    pub page: u32,
    /// Points from the left edge of the canvas.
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

/// What the tiles are cut from.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct TileSource {
    pub document: DocumentId,
    pub revision: Revision,
    pub colors: Colors,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Fit {
    Page,
    Width,
}

#[derive(Clone, Debug)]
struct Row {
    top: f64,
    width: f64,
    height: f64,
}

#[derive(Clone, Debug, Default)]
pub struct Layout {
    mode: PageMode,
    rotation: Rotation,
    pages: Vec<PageSize>,
    rows: Vec<Row>,
    width: f64,
}

impl Layout {
    pub fn new(pages: &[PageSize], mode: PageMode, rotation: Rotation) -> Self {
        let pages: Vec<_> = pages.iter().map(|page| rotation.size(*page)).collect();
        let mut top = 0.0;
        let rows: Vec<_> = pages
            .chunks(mode.pages_per_row())
            .map(|row| {
                let widths: f64 = row.iter().map(|p| f64::from(p.width)).sum();
                let height = row.iter().map(|p| f64::from(p.height)).fold(0.0, f64::max);
                let row = Row {
                    top,
                    width: widths + PAGE_GAP * (row.len() - 1) as f64,
                    height,
                };
                top += height + PAGE_GAP;
                row
            })
            .collect();
        let width = rows.iter().map(|row| row.width).fold(0.0, f64::max);
        Self {
            mode,
            rotation,
            pages,
            rows,
            width,
        }
    }

    pub fn mode(&self) -> PageMode {
        self.mode
    }

    pub fn rotation(&self) -> Rotation {
        self.rotation
    }

    /// Page sizes after the rotation.
    pub fn pages(&self) -> &[PageSize] {
        &self.pages
    }

    fn row_of(&self, page: u32) -> usize {
        page as usize / self.mode.pages_per_row()
    }

    pub fn page_top(&self, page: u32) -> f64 {
        self.rows[self.row_of(page)].top
    }

    pub fn page_left(&self, page: u32) -> f64 {
        let row = self.row_of(page);
        let first = row * self.mode.pages_per_row();
        let before = self.pages[first..page as usize]
            .iter()
            .map(|p| f64::from(p.width) + PAGE_GAP);
        (self.width - self.rows[row].width) / 2.0 + before.sum::<f64>()
    }

    /// Width of the canvas.
    pub fn width(&self) -> f64 {
        self.width
    }

    pub fn height(&self) -> f64 {
        self.rows.last().map_or(0.0, |row| row.top + row.height)
    }

    /// The vertical range that can be scrolled while `page` is shown. It is the
    /// whole document in continuous modes and one row in the others.
    pub fn band(&self, page: u32) -> Range<f64> {
        if self.mode.is_continuous() {
            return 0.0..self.height();
        }
        let row = &self.rows[self.row_of(page)];
        row.top..row.top + row.height
    }

    /// The first page of the next row, if there is one.
    pub fn next_page(&self, page: u32) -> Option<u32> {
        let next = (self.row_of(page) + 1) * self.mode.pages_per_row();
        (next < self.pages.len()).then_some(next as u32)
    }

    /// The first page of the row before.
    pub fn previous_page(&self, page: u32) -> Option<u32> {
        let row = self.row_of(page).checked_sub(1)?;
        Some((row * self.mode.pages_per_row()) as u32)
    }

    pub fn offset(&self, anchor: Anchor) -> f64 {
        self.page_top(anchor.page) + anchor.y
    }

    /// The anchor for a vertical canvas offset, limited to the document. It names
    /// the first page of the row. An offset inside a gap belongs to the row above.
    pub fn anchor_at(&self, x: f64, offset: f64) -> Anchor {
        let offset = offset.clamp(0.0, self.height());
        let row = self
            .rows
            .partition_point(|row| row.top <= offset)
            .saturating_sub(1);
        Anchor {
            page: (row * self.mode.pages_per_row()) as u32,
            x,
            y: offset - self.rows.get(row).map_or(0.0, |row| row.top),
        }
    }

    /// Pages in the rows that intersect the band from `top` to `top + height`.
    /// Outside continuous modes, limit the band with `band` first.
    pub fn visible_pages(&self, top: f64, height: f64) -> Range<u32> {
        let bottom = top + height;
        let first = self.rows.partition_point(|row| row.top + row.height <= top);
        let last = self.rows.partition_point(|row| row.top < bottom).max(first);
        let page = |row: usize| (row * self.mode.pages_per_row()).min(self.pages.len()) as u32;
        page(first)..page(last)
    }

    /// Pixels per point that fit the row of `page` in a view of this pixel size.
    pub fn fit_scale(&self, page: u32, fit: Fit, width: f64, height: f64) -> f64 {
        let row = &self.rows[self.row_of(page)];
        let by_width = width / row.width;
        match fit {
            Fit::Width => by_width,
            Fit::Page => by_width.min(height / row.height),
        }
    }

    /// Tiles that cover part of `page`. The ranges are in points from the top
    /// left corner of the page.
    pub fn tiles(
        &self,
        source: TileSource,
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
                    document: source.document,
                    revision: source.revision,
                    page,
                    rotation: self.rotation,
                    colors: source.colors,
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

    const SOURCE: TileSource = TileSource {
        document: DocumentId(1),
        revision: Revision(1),
        colors: Colors::Original,
    };

    fn page(width: f32, height: f32) -> PageSize {
        PageSize { width, height }
    }

    fn layout(mode: PageMode) -> Layout {
        Layout::new(&[page(600.0, 800.0); 3], mode, Rotation::default())
    }

    #[test]
    fn anchor_and_offset_are_inverse() {
        let layout = layout(PageMode::Continuous);
        for offset in [0.0, 10.5, 799.0, 808.0, 1200.25, layout.height()] {
            assert_eq!(layout.offset(layout.anchor_at(0.0, offset)), offset);
        }
        assert_eq!(layout.anchor_at(0.0, 808.0), Anchor::page_top(1));
        assert_eq!(layout.anchor_at(0.0, -50.0), Anchor::page_top(0));
        assert_eq!(layout.anchor_at(0.0, 1e9).page, 2);
    }

    #[test]
    fn visible_pages_follow_the_band() {
        let layout = layout(PageMode::Continuous);
        assert_eq!(layout.visible_pages(0.0, 800.0), 0..1);
        assert_eq!(layout.visible_pages(790.0, 100.0), 0..2);
        assert_eq!(layout.visible_pages(801.0, 2.0), 1..1);
        assert_eq!(layout.visible_pages(1e6, 100.0), 3..3);
    }

    #[test]
    fn facing_pages_share_a_row() {
        let layout = layout(PageMode::ContinuousFacing);
        assert_eq!(layout.width(), 1208.0);
        assert_eq!((layout.page_left(0), layout.page_left(1)), (0.0, 608.0));
        assert_eq!(layout.page_top(0), layout.page_top(1));
        // The last page has no partner, so it is centered.
        assert_eq!((layout.page_left(2), layout.page_top(2)), (304.0, 808.0));
        assert_eq!(layout.visible_pages(0.0, 900.0), 0..3);
        assert_eq!(layout.next_page(1), Some(2));
        assert_eq!(layout.next_page(2), None);
        assert_eq!(layout.previous_page(2), Some(0));
        assert_eq!(layout.previous_page(1), None);
    }

    #[test]
    fn only_continuous_modes_scroll_through_the_document() {
        assert_eq!(layout(PageMode::Single).band(1), 808.0..1608.0);
        assert_eq!(layout(PageMode::Facing).band(1), 0.0..800.0);
        assert_eq!(layout(PageMode::Continuous).band(1), 0.0..2416.0);
    }

    #[test]
    fn rotation_and_fit_use_the_turned_page() {
        let pages = [page(600.0, 800.0)];
        let layout = Layout::new(&pages, PageMode::Single, Rotation::new(1));
        assert_eq!((layout.width(), layout.height()), (800.0, 600.0));
        assert_eq!(layout.fit_scale(0, Fit::Width, 1600.0, 600.0), 2.0);
        assert_eq!(layout.fit_scale(0, Fit::Page, 1600.0, 600.0), 1.0);
    }

    #[test]
    fn tiles_cover_the_page_without_overlap() {
        let layout = layout(PageMode::Continuous);
        let tiles = layout.tiles(SOURCE, 0, 1.5, 0.0..600.0, 0.0..800.0);
        let area: u32 = tiles.iter().map(|t| t.width * t.height).sum();
        assert_eq!(area, 900 * 1200);
    }

    #[test]
    fn tiles_are_limited_to_the_ranges() {
        let layout = layout(PageMode::Continuous);
        let tiles = layout.tiles(SOURCE, 0, 1.0, 0.0..600.0, 520.0..530.0);
        assert!(tiles.iter().all(|t| t.y == 512));
        assert_eq!(tiles.len(), 2);

        let huge = [page(1e8, 1e8)];
        let layout = Layout::new(&huge, PageMode::Continuous, Rotation::default());
        let tiles = layout.tiles(SOURCE, 0, 20.0, 5000.0..5010.0, 0.0..10.0);
        assert_eq!(tiles.len(), 1);
        assert_eq!(tiles[0].x, 100_000 / TILE_SIZE * TILE_SIZE);
    }
}
