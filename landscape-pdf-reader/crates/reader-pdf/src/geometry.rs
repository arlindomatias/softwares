//! From PDF coordinates to points from the top left of the displayed page.

use pdfium_render::prelude::*;
use reader_core::{Destination, PageRect};

/// The displayed part of a page and the page's own rotation.
#[derive(Clone, Copy)]
pub struct PageBox {
    left: f32,
    bottom: f32,
    right: f32,
    top: f32,
    rotation: PdfPageRenderRotation,
}

impl PageBox {
    pub fn new(page: &PdfPage) -> Option<Self> {
        let bounds = page.boundaries().bounding().ok()?.bounds;
        Some(Self {
            left: bounds.left().value,
            bottom: bounds.bottom().value,
            right: bounds.right().value,
            top: bounds.top().value,
            rotation: page.rotation().ok()?,
        })
    }

    fn width(&self) -> f32 {
        self.right - self.left
    }

    fn height(&self) -> f32 {
        self.top - self.bottom
    }

    /// The visible part of `rect`, if there is any.
    pub fn rect(&self, rect: &PdfRect) -> Option<PageRect> {
        let left = rect.left().value.max(self.left) - self.left;
        let right = rect.right().value.min(self.right) - self.left;
        let bottom = rect.bottom().value.max(self.bottom) - self.bottom;
        let top = rect.top().value.min(self.top) - self.bottom;
        if left >= right || bottom >= top {
            return None;
        }
        let (width, height) = (self.width(), self.height());
        let (left, top, right, bottom) = match self.rotation {
            PdfPageRenderRotation::None => (left, height - top, right, height - bottom),
            PdfPageRenderRotation::Degrees90 => (bottom, left, top, right),
            PdfPageRenderRotation::Degrees180 => (width - right, bottom, width - left, top),
            PdfPageRenderRotation::Degrees270 => {
                (height - top, width - right, height - bottom, width - left)
            }
        };
        Some(PageRect {
            left,
            top,
            right,
            bottom,
        })
    }

    /// The distance of a target from the top, limited to the page.
    fn top_of(&self, target: &Target) -> Option<f32> {
        let (distance, height) = match self.rotation {
            PdfPageRenderRotation::None => (self.top - target.y?.1, self.height()),
            PdfPageRenderRotation::Degrees90 => (target.x?.0 - self.left, self.width()),
            PdfPageRenderRotation::Degrees180 => (target.y?.0 - self.bottom, self.height()),
            PdfPageRenderRotation::Degrees270 => (self.right - target.x?.1, self.width()),
        };
        distance.is_finite().then(|| distance.max(0.0).min(height))
    }
}

/// A destination in PDF coordinates of its page. A range runs from the lowest
/// to the highest value and is a single value for most destinations.
#[derive(Clone, Copy, PartialEq)]
pub struct Target {
    pub page: u32,
    x: Option<(f32, f32)>,
    y: Option<(f32, f32)>,
}

impl Target {
    /// Follows a direct destination or a GoTo action. Other actions, and pages
    /// that do not exist, give `None`.
    pub fn new(
        action: Option<PdfAction>,
        destination: Option<PdfDestination>,
        pages: u32,
    ) -> Option<Self> {
        // PDFium also returns the destination of an action for another file, so
        // the action decides first.
        let target = match action {
            None => Self::read(&destination?),
            Some(PdfAction::LocalDestination(action)) => Self::read(&action.destination().ok()?),
            Some(_) => None,
        };
        target.filter(|t| t.page < pages)
    }

    fn read(destination: &PdfDestination) -> Option<Self> {
        use PdfDestinationViewSettings as View;
        let page = u32::try_from(destination.page_index().ok()?).ok()?;
        let value = |points: Option<PdfPoints>| points.map(|p| (p.value, p.value));
        let (x, y) = match destination.view_settings() {
            Ok(View::SpecificCoordinatesAndZoom(x, y, _)) => (value(x), value(y)),
            Ok(View::FitPageHorizontallyToWindow(y) | View::FitBoundsHorizontallyToWindow(y)) => {
                (None, value(y))
            }
            Ok(View::FitPageVerticallyToWindow(x) | View::FitBoundsVerticallyToWindow(x)) => {
                (value(x), None)
            }
            Ok(View::FitPageToRectangle(rect)) => (
                Some((rect.left().value, rect.right().value)),
                Some((rect.bottom().value, rect.top().value)),
            ),
            _ => (None, None),
        };
        Some(Self { page, x, y })
    }

    /// Whether `on_page` needs the box of the page.
    pub fn has_position(&self) -> bool {
        self.x.is_some() || self.y.is_some()
    }

    pub fn on_page(&self, page: Option<PageBox>) -> Destination {
        Destination {
            page: self.page,
            top: page.and_then(|page| page.top_of(self)),
        }
    }
}
