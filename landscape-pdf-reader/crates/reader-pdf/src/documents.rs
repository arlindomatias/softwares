use std::collections::HashMap;
use std::fs::{self, File, Metadata};
use std::io;
#[cfg(unix)]
use std::os::unix::fs::MetadataExt;
use std::path::Path;
use std::ptr;
use std::time::{SystemTime, UNIX_EPOCH};

use pdfium_render::prelude::*;
use reader_core::protocol::{FileId, MAX_FRAME, OpenError, Password, Properties, TileKey};
use reader_core::{Colors, Destination, DocumentId, PageSize, Revision};

use crate::geometry::{PageBox, Target};
use crate::text::one_line;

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

/// Limits for the outline, so that a hostile file cannot fill a frame.
const MAX_OUTLINE: usize = 10_000;
const MAX_TITLE: usize = 300;
const MAX_LABEL: usize = 32;
/// Characters of one text in the properties.
const MAX_PROPERTY: usize = 2000;
/// Bytes of all labels. A document above it shows page numbers.
const MAX_LABELS: usize = 16 * 1024 * 1024;

/// The store makes the same one in `fingerprint.rs`.
#[cfg(unix)]
fn file_id(file: &File) -> io::Result<FileId> {
    let file = file.metadata()?;
    let seconds = file.mtime().saturating_mul(1_000_000_000);
    Ok(FileId {
        device: file.dev(),
        inode: file.ino(),
        size: file.size(),
        mtime: seconds.saturating_add(file.mtime_nsec()),
    })
}

#[cfg(windows)]
fn file_id(file: &File) -> io::Result<FileId> {
    let file = winapi_util::file::information(file)?;
    Ok(FileId {
        device: file.volume_serial_number(),
        inode: file.file_index(),
        size: file.file_size(),
        mtime: file.last_write_time().unwrap_or(0) as i64,
    })
}

/// The file that was just checked, even if its path changes now.
#[cfg(unix)]
fn pdfium_path(file: &File, _: &Path) -> String {
    use std::os::fd::AsRawFd;
    format!("/proc/self/fd/{}", file.as_raw_fd())
}

#[cfg(windows)]
fn pdfium_path(_: &File, path: &Path) -> String {
    path.to_string_lossy().into_owned()
}

/// A chapter with its depth and target.
pub type Chapter = (String, u32, Option<Target>);

pub struct Document<'a> {
    revision: Revision,
    sizes: Vec<PageSize>,
    labels: Vec<String>,
    metadata: Metadata,
    // Pages that were loaded before. `None` is a damaged page.
    boxes: HashMap<u32, Option<PageBox>>,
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
        password: Option<&Password>,
    ) -> Result<(FileId, Vec<PageSize>), OpenError> {
        self.close(id);
        let unreadable = |e: std::io::Error| OpenError::Unreadable(e.to_string());
        // Checked before opening, because opening a named pipe would block.
        if !fs::metadata(path).map_err(unreadable)?.is_file() {
            return Err(OpenError::Unreadable("not a regular file".into()));
        }
        let file = File::open(path).map_err(unreadable)?;
        let opened = file_id(&file).map_err(unreadable)?;
        let metadata = file.metadata().map_err(unreadable)?;
        // C text ends at a zero, so no password can hold one.
        let password = password.map(|password| password.0.replace('\0', ""));
        let loaded = self.load(&file, path, password.as_deref());
        let (pdf, labels) = loaded.map_err(|error| match open_error(error) {
            OpenError::PasswordRequired if password.is_some() => OpenError::WrongPassword,
            error => error,
        })?;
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
                labels,
                metadata,
                boxes: HashMap::new(),
                page: None,
                pdf,
            },
        );
        Ok((opened, sizes))
    }

    /// PDFium's own file access is read-only. The labels are read here because
    /// `pdfium-render` can only read them by loading every page.
    fn load(
        &self,
        file: &File,
        path: &Path,
        password: Option<&str>,
    ) -> Result<(PdfDocument<'a>, Vec<String>), PdfiumError> {
        let pdfium = self.pdfium.bindings();
        let path = pdfium_path(file, path);
        let mut labels = Vec::new();
        let mut bytes = 0;
        // SAFETY: the handle is only used here until `PdfDocument` takes it. Each
        // buffer has the length that PDFium is told.
        let pdf = unsafe {
            let handle = pdfium.FPDF_LoadDocument(&path, password);
            if !handle.is_null() {
                for page in 0..pdfium.FPDF_GetPageCount(handle) {
                    let length = pdfium.FPDF_GetPageLabel(handle, page, ptr::null_mut(), 0);
                    // The document defines no labels.
                    if length == 0 && labels.is_empty() {
                        break;
                    }
                    let mut text = vec![0u8; length as usize];
                    pdfium.FPDF_GetPageLabel(handle, page, text.as_mut_ptr().cast(), length);
                    let label = label(&text);
                    bytes += label.len();
                    if bytes > MAX_LABELS {
                        labels.clear();
                        break;
                    }
                    labels.push(label);
                }
            }
            self.pdfium.load_pdf_from_handle(handle)?
        };
        Ok((pdf, labels))
    }

    /// The open document, unless `revision` is stale.
    pub fn get(&mut self, id: DocumentId, revision: Revision) -> Option<&mut Document<'a>> {
        self.open.get_mut(&id).filter(|d| d.revision == revision)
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
        let size = tile.rotation.size(*size);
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
        let rotation = match tile.rotation.quarter_turns() {
            0 => PdfPageRenderRotation::None,
            1 => PdfPageRenderRotation::Degrees90,
            2 => PdfPageRenderRotation::Degrees180,
            _ => PdfPageRenderRotation::Degrees270,
        };
        // The size is that of the whole turned page. The bitmap clips it to the tile.
        // pdfium-render asks for RGB byte order by default.
        let config = PdfRenderConfig::new()
            .set_fixed_size(full_width, full_height)
            .set_origin(left as i32 - tile.x as i32, top as i32 - tile.y as i32)
            .rotate(rotation, false)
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
        if tile.colors == Colors::Night {
            to_night(&mut rgba);
        }
        Ok(rgba)
    }
}

impl Document<'_> {
    pub fn page_count(&self) -> u32 {
        self.sizes.len() as u32
    }

    pub fn labels(&self) -> &[String] {
        &self.labels
    }

    pub fn properties(&self) -> Properties {
        use PdfDocumentMetadataTagType as Tag;
        let metadata = self.pdf.metadata();
        let text = |tag| {
            let found = metadata.iter().find(|t| t.tag_type() == tag);
            found.map_or_else(String::new, |t| one_line(t.value(), MAX_PROPERTY))
        };
        let seconds = |time: io::Result<SystemTime>| {
            let since = time.ok()?.duration_since(UNIX_EPOCH).ok()?;
            i64::try_from(since.as_secs()).ok()
        };
        Properties {
            title: text(Tag::Title),
            author: text(Tag::Author),
            subject: text(Tag::Subject),
            keywords: text(Tag::Keywords),
            creator: text(Tag::Creator),
            producer: text(Tag::Producer),
            created: text(Tag::CreationDate),
            modified: text(Tag::ModificationDate),
            version: version(self.pdf.version()),
            file_size: self.metadata.len(),
            file_created: seconds(self.metadata.created()),
            file_modified: seconds(self.metadata.modified()),
        }
    }

    /// Runs `read` on a page. The page for the next render stays loaded.
    /// Returns `None` for a damaged page.
    pub fn with_page<T>(
        &mut self,
        number: u32,
        read: impl FnOnce(&PdfPage, &PageBox) -> T,
    ) -> Option<T> {
        if number >= self.page_count() {
            return None;
        }
        let loaded;
        let page = match &self.page {
            Some((n, page)) if *n == number => Some(page),
            _ => {
                loaded = self.pdf.pages().get(number as i32).ok();
                loaded.as_ref()
            }
        };
        let page_box = page.and_then(PageBox::new);
        self.boxes.insert(number, page_box);
        Some(read(page?, &page_box?))
    }

    /// Loads the page of the first target whose page was never loaded.
    /// Returns false when there is none.
    pub fn load_target(&mut self, mut targets: impl Iterator<Item = Target>) -> bool {
        let next = targets.find(|t| t.has_position() && !self.boxes.contains_key(&t.page));
        if let Some(target) = next {
            self.with_page(target.page, |_, _| ());
        }
        next.is_some()
    }

    pub fn destination(&self, target: &Target) -> Destination {
        target.on_page(self.boxes.get(&target.page).copied().flatten())
    }

    /// At most `count` chapters after the first `skip`, in reading order.
    pub fn chapters(&self, skip: usize, count: usize) -> Vec<Chapter> {
        // The iterator never visits a chapter twice and does not recurse.
        let mut depths = HashMap::new();
        let mut chapters = Vec::new();
        let bookmarks = self.pdf.bookmarks();
        for (index, bookmark) in bookmarks.iter().take(MAX_OUTLINE).enumerate() {
            if index == skip + count {
                break;
            }
            let parent = bookmark.parent().and_then(|p| depths.get(&p).copied());
            let depth = parent.map_or(0, |depth: u32| depth + 1);
            if index >= skip {
                let title = one_line(&bookmark.title().unwrap_or_default(), MAX_TITLE);
                let target =
                    Target::new(bookmark.action(), bookmark.destination(), self.page_count());
                chapters.push((title, depth, target));
            }
            depths.insert(bookmark, depth);
        }
        chapters
    }
}

fn version(version: PdfDocumentVersion) -> String {
    use PdfDocumentVersion as Version;
    match version {
        Version::Unset => "",
        Version::Pdf1_0 => "1.0",
        Version::Pdf1_1 => "1.1",
        Version::Pdf1_2 => "1.2",
        Version::Pdf1_3 => "1.3",
        Version::Pdf1_4 => "1.4",
        Version::Pdf1_5 => "1.5",
        Version::Pdf1_6 => "1.6",
        Version::Pdf1_7 => "1.7",
        Version::Pdf2_0 => "2.0",
        Version::Other(version) => return format!("{}.{}", version / 10, version % 10),
    }
    .into()
}

fn label(utf16: &[u8]) -> String {
    let units = utf16.as_chunks().0.iter().map(|b| u16::from_le_bytes(*b));
    let text: String = char::decode_utf16(units.take_while(|unit| *unit != 0))
        .map(|c| c.unwrap_or(char::REPLACEMENT_CHARACTER))
        .collect();
    one_line(&text, MAX_LABEL)
}

const NIGHT_PAPER: u8 = 0x1a;

/// Inverts the lightness and keeps the hue. White becomes `NIGHT_PAPER` and black
/// becomes 230, which is easier on the eyes than white.
fn to_night(rgba: &mut [u8]) {
    let paper = [NIGHT_PAPER, NIGHT_PAPER, NIGHT_PAPER, 255];
    // Most pixels repeat the one before.
    let mut last = ([255; 4], paper);
    for pixel in rgba.as_chunks_mut::<4>().0 {
        if *pixel != last.0 {
            let [r, g, b, _] = pixel.map(i32::from);
            let luma = (77 * r + 150 * g + 29 * b) >> 8;
            // The same shift for each channel keeps the hue.
            let night = |channel: i32| {
                let inverted = (channel + 255 - 2 * luma).clamp(0, 255);
                NIGHT_PAPER + ((inverted * 205) >> 8) as u8
            };
            last = (*pixel, [night(r), night(g), night(b), 255]);
        }
        *pixel = last.1;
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
        PdfiumError::PdfiumLibraryInternalError(PdfiumInternalError::FormatError) => {
            OpenError::Malformed("the file is damaged or incomplete".into())
        }
        other => OpenError::Malformed(format!("{other:?}")),
    }
}

fn render_error(error: PdfiumError) -> String {
    format!("{error:?}")
}
