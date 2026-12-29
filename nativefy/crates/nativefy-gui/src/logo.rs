//! The logo, rendered from `nativefy.svg` as raw RGBA pixels.

use std::sync::LazyLock;

use iced::widget::image::{Handle, Image};
use iced::window::{Icon, icon};

const SIDE: u32 = 64;
const PIXELS: &[u8] = include_bytes!("../assets/logo-64.rgba");

/// One handle, so that the renderer keeps its cached copy.
static HANDLE: LazyLock<Handle> = LazyLock::new(|| Handle::from_rgba(SIDE, SIDE, PIXELS));

pub fn icon() -> Option<Icon> {
    icon::from_rgba(PIXELS.to_vec(), SIDE, SIDE).ok()
}

/// A side and RGBA pixels.
pub fn tray() -> (u32, &'static [u8]) {
    (SIDE, PIXELS)
}

pub fn view() -> Image {
    Image::new(HANDLE.clone()).width(32).height(32)
}

#[cfg(test)]
mod tests {
    #[test]
    fn the_pixels_make_a_valid_icon() {
        assert!(super::icon().is_some());
    }
}
