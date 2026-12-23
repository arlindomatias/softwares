//! Tile cache and render requests, shared by all viewers.

use std::collections::{BTreeMap, HashMap, HashSet};

use eframe::egui::{ColorImage, Context, TextureHandle, TextureId, TextureOptions};
use reader_core::protocol::{TileKey, ToWorker};
use reader_core::{RequestId, ViewerId};

pub const CACHE_BYTES: usize = 256 * 1024 * 1024;

enum Picture {
    Pending(ColorImage),
    Uploaded(TextureHandle),
}

struct Entry {
    picture: Picture,
    bytes: usize,
    used: u64,
}

#[derive(Default)]
pub struct Tiles {
    entries: HashMap<TileKey, Entry>,
    requests: HashMap<TileKey, RequestId>,
    failed: HashSet<TileKey>,
    visible: BTreeMap<ViewerId, Vec<TileKey>>,
    clock: u64,
    next_request: u64,
}

impl Tiles {
    /// Records what a viewer shows. Returns the cancels and requests this causes.
    pub fn show(&mut self, viewer: ViewerId, tiles: Vec<TileKey>) -> Vec<ToWorker> {
        self.clock += 1;
        for tile in &tiles {
            if let Some(entry) = self.entries.get_mut(tile) {
                entry.used = self.clock;
            }
        }
        self.visible.insert(viewer, tiles);
        let mut messages = self.cancel_hidden();
        for tile in &self.visible[&viewer] {
            if self.entries.contains_key(tile)
                || self.requests.contains_key(tile)
                || self.failed.contains(tile)
            {
                continue;
            }
            self.next_request += 1;
            let request = RequestId(self.next_request);
            self.requests.insert(*tile, request);
            messages.push(ToWorker::Render {
                request,
                tile: *tile,
            });
        }
        messages
    }

    pub fn close_viewer(&mut self, viewer: ViewerId) -> Vec<ToWorker> {
        self.visible.remove(&viewer);
        self.cancel_hidden()
    }

    fn cancel_hidden(&mut self) -> Vec<ToWorker> {
        let visible: HashSet<_> = self.visible.values().flatten().collect();
        self.requests
            .extract_if(|tile, _| !visible.contains(tile))
            .map(|(_, request)| ToWorker::Cancel { request })
            .collect()
    }

    pub fn viewers_showing(&self, tile: &TileKey) -> Vec<ViewerId> {
        self.visible
            .iter()
            .filter(|(_, tiles)| tiles.contains(tile))
            .map(|(viewer, _)| *viewer)
            .collect()
    }

    pub fn insert(&mut self, tile: TileKey, image: ColorImage) {
        self.requests.remove(&tile);
        self.entries.insert(
            tile,
            Entry {
                bytes: image.pixels().len() * 4,
                picture: Picture::Pending(image),
                used: self.clock,
            },
        );
    }

    /// A failed tile is not requested again.
    pub fn fail(&mut self, tile: TileKey) {
        self.requests.remove(&tile);
        self.failed.insert(tile);
    }

    /// The tile of a request that was dropped while still wanted.
    pub fn dropped(&mut self, request: RequestId) -> Option<TileKey> {
        let tile = *self.requests.iter().find(|(_, r)| **r == request)?.0;
        self.requests.remove(&tile);
        Some(tile)
    }

    /// The texture of a cached tile. Uploads it on first use.
    pub fn texture(&mut self, ctx: &Context, tile: &TileKey) -> Option<TextureId> {
        let entry = self.entries.get_mut(tile)?;
        if let Picture::Pending(image) = &mut entry.picture {
            let image = std::mem::take(image);
            entry.picture =
                Picture::Uploaded(ctx.load_texture("tile", image, TextureOptions::LINEAR));
        }
        match &entry.picture {
            Picture::Uploaded(texture) => Some(texture.id()),
            Picture::Pending(_) => None,
        }
    }

    /// Cached tiles of the same page at other scales, the closest scale last.
    pub fn other_scales(&mut self, wanted: &TileKey) -> Vec<TileKey> {
        let mut tiles = Vec::new();
        for (tile, entry) in &mut self.entries {
            if tile.document == wanted.document
                && tile.revision == wanted.revision
                && tile.page == wanted.page
                && tile.scale_milli != wanted.scale_milli
            {
                entry.used = self.clock;
                tiles.push(*tile);
            }
        }
        tiles.sort_by_key(|tile| {
            let distance = tile.scale_milli.abs_diff(wanted.scale_milli);
            (std::cmp::Reverse(distance), tile.scale_milli)
        });
        tiles
    }

    /// Frees the least recently used tiles above `limit` bytes. Tiles on screen
    /// stay, because evicting them would only cause new requests.
    pub fn evict(&mut self, limit: usize) {
        let mut total: usize = self.entries.values().map(|entry| entry.bytes).sum();
        if total <= limit {
            return;
        }
        let visible: HashSet<_> = self.visible.values().flatten().collect();
        let mut hidden: Vec<_> = self
            .entries
            .iter()
            .filter(|(tile, _)| !visible.contains(tile))
            .map(|(tile, entry)| (entry.used, *tile))
            .collect();
        hidden.sort_by_key(|(used, _)| *used);
        for (_, tile) in hidden {
            if total <= limit {
                break;
            }
            total -= self.entries.remove(&tile).map_or(0, |entry| entry.bytes);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use eframe::egui::Color32;
    use reader_core::{DocumentId, Revision};

    const A: ViewerId = ViewerId(1);
    const B: ViewerId = ViewerId(2);

    fn tile(page: u32, scale_milli: u32) -> TileKey {
        TileKey {
            document: DocumentId(1),
            revision: Revision(1),
            page,
            scale_milli,
            x: 0,
            y: 0,
            width: 10,
            height: 10,
        }
    }

    fn image() -> ColorImage {
        ColorImage::filled([10, 10], Color32::WHITE)
    }

    fn requested(messages: &[ToWorker]) -> Vec<TileKey> {
        let tile = |m: &ToWorker| match m {
            ToWorker::Render { tile, .. } => Some(*tile),
            _ => None,
        };
        messages.iter().filter_map(tile).collect()
    }

    fn cancels(messages: &[ToWorker]) -> usize {
        let cancel = |m: &&ToWorker| matches!(m, ToWorker::Cancel { .. });
        messages.iter().filter(cancel).count()
    }

    #[test]
    fn a_tile_is_requested_once() {
        let mut tiles = Tiles::default();
        let (first, second) = (tile(0, 1000), tile(1, 1000));
        assert_eq!(
            requested(&tiles.show(A, vec![first, second])),
            [first, second]
        );
        assert!(tiles.show(B, vec![first]).is_empty());
        tiles.insert(first, image());
        tiles.fail(second);
        assert!(tiles.show(A, vec![first, second]).is_empty());
        assert_eq!(tiles.viewers_showing(&first), [A, B]);
    }

    #[test]
    fn a_request_is_cancelled_only_when_no_viewer_shows_it() {
        let mut tiles = Tiles::default();
        let (shared, own, next) = (tile(0, 1000), tile(1, 1000), tile(2, 1000));
        tiles.show(A, vec![shared, own]);
        tiles.show(B, vec![shared]);
        let messages = tiles.show(A, vec![next]);
        assert_eq!((cancels(&messages), requested(&messages)), (1, vec![next]));
        assert_eq!(cancels(&tiles.close_viewer(B)), 1);
        // A cancelled tile can be requested again.
        assert_eq!(requested(&tiles.show(A, vec![next, own])), [own]);
    }

    #[test]
    fn a_dropped_request_can_be_repeated() {
        let mut tiles = Tiles::default();
        let messages = tiles.show(A, vec![tile(0, 1000)]);
        let ToWorker::Render { request, .. } = messages[0] else {
            panic!();
        };
        assert_eq!(tiles.dropped(request), Some(tile(0, 1000)));
        assert_eq!(tiles.dropped(request), None);
        assert_eq!(tiles.show(A, vec![tile(0, 1000)]).len(), 1);
    }

    #[test]
    fn eviction_removes_the_oldest_hidden_tiles_and_keeps_visible_ones() {
        let mut tiles = Tiles::default();
        let all: Vec<_> = (0..4).map(|page| tile(page, 1000)).collect();
        for tile in &all {
            tiles.show(A, vec![*tile]);
            tiles.insert(*tile, image());
        }
        tiles.show(A, vec![all[0]]);
        tiles.evict(800);
        let kept = |tiles: &Tiles| -> Vec<bool> {
            all.iter().map(|t| tiles.entries.contains_key(t)).collect()
        };
        assert_eq!(kept(&tiles), [true, false, false, true]);
        tiles.evict(0);
        assert_eq!(kept(&tiles), [true, false, false, false]);
    }

    #[test]
    fn the_closest_other_scale_is_drawn_last() {
        let mut tiles = Tiles::default();
        for tile in [
            tile(0, 1000),
            tile(0, 1900),
            tile(0, 2000),
            tile(0, 4000),
            tile(1, 2100),
        ] {
            tiles.insert(tile, image());
        }
        let scales: Vec<_> = tiles
            .other_scales(&tile(0, 2000))
            .iter()
            .map(|tile| tile.scale_milli)
            .collect();
        assert_eq!(scales, [4000, 1000, 1900]);
    }
}
