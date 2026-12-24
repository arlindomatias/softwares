//! Reading state and worker contracts. No GUI, PDFium or OS-specific code.

pub mod annotations;
pub mod chat;
pub mod layout;
pub mod protocol;
pub mod selection;
pub mod services;
pub mod session;
pub mod workspace;

use serde::{Deserialize, Serialize};

macro_rules! id {
    ($($name:ident),*) => {$(
        #[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
        pub struct $name(pub u64);
    )*};
}

id!(DocumentId, SubtabId, ViewerId, RequestId);

/// Changes each time a document's file is loaded again.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct Revision(pub u64);

/// Page size in PDF points, after the page's own rotation.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct PageSize {
    pub width: f32,
    pub height: f32,
}

/// A rectangle in points from the top left corner of a page, before `Rotation`.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct PageRect {
    pub left: f32,
    pub top: f32,
    pub right: f32,
    pub bottom: f32,
}

/// Clockwise quarter turns chosen by the reader, on top of the page's own rotation.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct Rotation(u8);

impl Rotation {
    pub fn new(quarter_turns: u8) -> Self {
        Self(quarter_turns % 4)
    }

    pub fn quarter_turns(self) -> u8 {
        self.0 % 4
    }

    pub fn clockwise(self) -> Self {
        Self::new(self.quarter_turns() + 1)
    }

    pub fn size(self, page: PageSize) -> PageSize {
        if self.0.is_multiple_of(2) {
            return page;
        }
        PageSize {
            width: page.height,
            height: page.width,
        }
    }

    /// Where a point of the rotated page is on `page` before the rotation.
    pub fn point_before(self, x: f32, y: f32, page: PageSize) -> (f32, f32) {
        let point = PageRect {
            left: x,
            top: y,
            right: x,
            bottom: y,
        };
        let back = Self::new(4 - self.quarter_turns()).rect(point, self.size(page));
        (back.left, back.top)
    }

    /// Where a rectangle of `page` is after the rotation.
    pub fn rect(self, rect: PageRect, page: PageSize) -> PageRect {
        let PageRect {
            left,
            top,
            right,
            bottom,
        } = rect;
        let (width, height) = (page.width, page.height);
        let (left, top, right, bottom) = match self.quarter_turns() {
            0 => (left, top, right, bottom),
            1 => (height - bottom, left, height - top, right),
            2 => (width - right, height - bottom, width - left, height - top),
            _ => (top, width - right, bottom, width - left),
        };
        PageRect {
            left,
            top,
            right,
            bottom,
        }
    }
}

/// How page pixels are drawn.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Colors {
    #[default]
    Original,
    /// Light paper becomes dark and hues are kept.
    Night,
}

/// A place inside a document, such as the target of a link.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct Destination {
    pub page: u32,
    /// Points from the top of the page, before `Rotation`.
    pub top: Option<f32>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn four_quarter_turns_return_a_rectangle_to_its_place() {
        let mut page = PageSize {
            width: 600.0,
            height: 800.0,
        };
        let start = PageRect {
            left: 10.0,
            top: 20.0,
            right: 110.0,
            bottom: 50.0,
        };
        let turn = Rotation::new(1);
        let mut rect = turn.rect(start, page);
        // The top left corner of the page is now at the top right.
        assert_eq!((rect.left, rect.top), (750.0, 10.0));
        for _ in 0..3 {
            page = turn.size(page);
            rect = turn.rect(rect, page);
        }
        assert_eq!(rect, start);
        for turns in 0..4 {
            let turn = Rotation::new(turns);
            let turned = turn.rect(start, page_a());
            let center = (
                (turned.left + turned.right) / 2.0,
                (turned.top + turned.bottom) / 2.0,
            );
            let center = turn.point_before(center.0, center.1, page_a());
            assert_eq!(center, (60.0, 35.0));
        }
        let half = Rotation::new(2);
        let twice = turn.rect(turn.rect(start, page_a()), turn.size(page_a()));
        assert_eq!(half.rect(start, page_a()), twice);
    }

    fn page_a() -> PageSize {
        PageSize {
            width: 600.0,
            height: 800.0,
        }
    }
}
