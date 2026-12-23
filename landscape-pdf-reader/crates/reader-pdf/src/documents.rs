use std::collections::HashMap;
use std::fs::{self, File};
use std::path::Path;

use pdfium_render::prelude::*;
use reader_core::protocol::{MAX_FRAME, OpenError, TileKey};
use reader_core::{DocumentId, PageSize, Revision};

/// Leaves room in a frame for the fields around the pixels.
const MAX_TILE_BYTES: u64 = MAX_FRAME as u64 - 1024;

/// PDFium draws glyphs cut by the bitmap edge differently, which shows as a
/// seam. Tiles are rendered with this many extra pixels and then cropped.
const MARGIN: u32 = 32;

/// US Letter, PDFium's own default for a page without a size.
const DEFAULT_SIZE: PageSize = PageSize {
    width: 612.0,
    height: 792.0,
};

struct Document<'a> {
    revision: Revision,
    sizes: Vec<PageSize>,
    // Loading a page parses its content, so the last one stays loaded.
    // It must drop before `pdf`, so it is declared first.
    page: Option<(u32, PdfPage<'a>)>,
    pdf: PdfDocument<'a>,
}

pub struct Documents<'a> {
    pdfium: &'a Pdfium,
    open: HashMap<DocumentId, Document<'a>>,
}

impl<'a> Documents<'a> {
    pub fn new(pdfium: &'a Pdfium) -> Self {
        Self {
            pdfium,
            open: HashMap::new(),
        }
    }

    pub fn open(
        &mut self,
        id: DocumentId,
        revision: Revision,
        path: &Path,
    ) -> Result<Vec<PageSize>, OpenError> {
        self.close(id);
        let unreadable = |e: std::io::Error| OpenError::Unreadable(e.to_string());
        // Checked before opening, because opening a named pipe would block.
        if !fs::metadata(path).map_err(unreadable)?.is_file() {
            return Err(OpenError::Unreadable("not a regular file".into()));
        }
        let file = File::open(path).map_err(unreadable)?;
        let pdf = self
            .pdfium
            .load_pdf_from_reader(file, None)
            .map_err(open_error)?;
        let pages = pdf.pages();
        // A damaged page must not block the others. Rendering it fails later.
        let sizes: Vec<PageSize> = pages
            .as_range()
            .map(|index| {
                pages
                    .page_size(index)
                    .map_or(DEFAULT_SIZE, |size| PageSize {
                        width: size.width().value,
                        height: size.height().value,
                    })
            })
            .collect();
        if sizes.is_empty() {
            return Err(OpenError::Malformed("no pages".into()));
        }
        self.open.insert(
            id,
            Document {
                revision,
                sizes: sizes.clone(),
                page: None,
                pdf,
            },
        );
        Ok(sizes)
    }

    pub fn close(&mut self, id: DocumentId) {
        self.open.remove(&id);
    }

    pub fn render(&mut self, tile: &TileKey) -> Result<Vec<u8>, String> {
        let document = self
            .open
            .get_mut(&tile.document)
            .ok_or("unknown document")?;
        if document.revision != tile.revision {
            return Err("stale revision".into());
        }
        let size = document
            .sizes
            .get(tile.page as usize)
            .ok_or("page out of range")?;

        // Same rounding as `Layout::tiles`.
        let page_width = (f64::from(size.width) * tile.scale()).ceil() as u32;
        let page_height = (f64::from(size.height) * tile.scale()).ceil() as u32;
        let (Ok(full_width), Ok(full_height)) =
            (i32::try_from(page_width), i32::try_from(page_height))
        else {
            return Err("scale too large".into());
        };
        let inside = |start: u32, length: u32, end: u32| {
            length > 0 && start.checked_add(length).is_some_and(|e| e <= end)
        };
        if !inside(tile.x, tile.width, page_width) || !inside(tile.y, tile.height, page_height) {
            return Err("tile outside the page".into());
        }
        let padded = |length: u32| u64::from(length) + 2 * u64::from(MARGIN);
        if padded(tile.width) * padded(tile.height) * 4 > MAX_TILE_BYTES {
            return Err("tile too large".into());
        }

        if document.page.as_ref().is_none_or(|(n, _)| *n != tile.page) {
            document.page = None;
            let page = document.pdf.pages().get(tile.page as i32);
            document.page = Some((tile.page, page.map_err(render_error)?));
        }
        let (_, page) = document.page.as_ref().ok_or("page not loaded")?;

        let left = tile.x.min(MARGIN);
        let top = tile.y.min(MARGIN);
        let width = left + tile.width + MARGIN.min(page_width - tile.x - tile.width);
        let height = top + tile.height + MARGIN.min(page_height - tile.y - tile.height);
        let mut pixels = vec![255; width as usize * height as usize * 4];
        let mut bitmap = PdfBitmap::from_bytes(
            width as i32,
            height as i32,
            PdfBitmapFormat::BGRx,
            &mut pixels,
        )
        .map_err(render_error)?;
        // The size is that of the whole page. The bitmap clips it to the tile.
        // pdfium-render asks for RGB byte order by default.
        let config = PdfRenderConfig::new()
            .set_fixed_size(full_width, full_height)
            .set_origin(left as i32 - tile.x as i32, top as i32 - tile.y as i32)
            .clear_before_rendering(false);
        page.render_into_bitmap_with_config(&mut bitmap, &config)
            .map_err(render_error)?;
        drop(bitmap);

        let mut rgba = Vec::with_capacity((tile.width * tile.height * 4) as usize);
        for row in pixels
            .chunks_exact(width as usize * 4)
            .skip(top as usize)
            .take(tile.height as usize)
        {
            rgba.extend_from_slice(&row[left as usize * 4..][..tile.width as usize * 4]);
        }
        Ok(rgba)
    }
}

fn open_error(error: PdfiumError) -> OpenError {
    match error {
        PdfiumError::PdfiumLibraryInternalError(PdfiumInternalError::PasswordError) => {
            OpenError::PasswordRequired
        }
        PdfiumError::PdfiumLibraryInternalError(PdfiumInternalError::FileError) => {
            OpenError::Unreadable("PDFium could not read the file".into())
        }
        other => OpenError::Malformed(format!("{other:?}")),
    }
}

fn render_error(error: PdfiumError) -> String {
    format!("{error:?}")
}
