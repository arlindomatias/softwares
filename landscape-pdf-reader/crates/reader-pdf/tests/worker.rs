//! Drives the real worker binary over its stdin and stdout.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};

use reader_core::protocol::{
    FromWorker, Glyph, Link, LinkTarget, MAX_MATCHES, Match, OpenError, OutlineItem, Password,
    TileKey, ToWorker, read_message, write_message,
};
use reader_core::selection;
use reader_core::{
    Colors, Destination, DocumentId, PageRect, PageSize, RequestId, Revision, Rotation,
};

const LIBRARY: &str = if cfg!(windows) {
    concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../vendor/pdfium/bin/pdfium.dll"
    )
} else {
    concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../vendor/pdfium/lib/libpdfium.so"
    )
};
const DOCUMENT: DocumentId = DocumentId(1);
const REVISION: Revision = Revision(1);

const WHITE: [u8; 4] = [255, 255, 255, 255];
const RED: [u8; 4] = [255, 0, 0, 255];
const GREEN: [u8; 4] = [0, 255, 0, 255];
const BLUE: [u8; 4] = [0, 0, 255, 255];

struct Worker {
    child: Child,
    stdin: Option<ChildStdin>,
    stdout: ChildStdout,
}

impl Worker {
    fn start() -> Self {
        assert!(Path::new(LIBRARY).exists(), "run scripts/fetch-pdfium.sh");
        let mut child = Command::new(env!("CARGO_BIN_EXE_reader-pdf-worker"))
            .arg(LIBRARY)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        Self {
            stdin: child.stdin.take(),
            stdout: child.stdout.take().unwrap(),
            child,
        }
    }

    fn send(&mut self, message: &ToWorker) {
        write_message(self.stdin.as_mut().unwrap(), message).unwrap();
    }

    fn receive(&mut self) -> FromWorker {
        loop {
            let message = self.receive_any();
            if !matches!(message, FromWorker::Working { .. }) {
                return message;
            }
        }
    }

    fn receive_any(&mut self) -> FromWorker {
        read_message(&mut self.stdout).unwrap().unwrap()
    }

    fn open(&mut self, path: &Path) -> Result<Vec<PageSize>, OpenError> {
        self.open_revision(path, REVISION)
    }

    fn open_revision(
        &mut self,
        path: &Path,
        revision: Revision,
    ) -> Result<Vec<PageSize>, OpenError> {
        self.open_with(path, revision, None)
    }

    fn open_with(
        &mut self,
        path: &Path,
        revision: Revision,
        password: Option<&str>,
    ) -> Result<Vec<PageSize>, OpenError> {
        self.send(&ToWorker::Open {
            document: DOCUMENT,
            revision,
            path: path.into(),
            password: password.map(|password| Password(password.into())),
        });
        match self.receive() {
            FromWorker::Opened {
                document: DOCUMENT,
                revision: r,
                pages,
                ..
            } if r == revision => Ok(pages),
            FromWorker::OpenFailed {
                document: DOCUMENT,
                revision: r,
                error,
            } if r == revision => Err(error),
            other => panic!("unexpected reply: {other:?}"),
        }
    }

    fn render(&mut self, sent: TileKey) -> Result<Vec<u8>, String> {
        let id = RequestId(7);
        self.send(&ToWorker::Render {
            request: id,
            tile: sent,
        });
        match self.receive() {
            FromWorker::Rendered {
                request,
                tile,
                rgba,
            } => {
                assert_eq!((request, tile), (id, sent));
                assert_eq!(rgba.len() as u32, tile.width * tile.height * 4);
                Ok(rgba)
            }
            FromWorker::RenderFailed {
                request,
                tile,
                message,
            } => {
                assert_eq!((request, tile), (id, sent));
                Err(message)
            }
            other => panic!("unexpected reply: {other:?}"),
        }
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn tile(page: u32, scale_milli: u32, x: u32, y: u32, width: u32, height: u32) -> TileKey {
    TileKey {
        document: DOCUMENT,
        revision: REVISION,
        page,
        rotation: Rotation::default(),
        colors: Colors::Original,
        scale_milli,
        x,
        y,
        width,
        height,
    }
}

fn pixel(rgba: &[u8], width: u32, x: u32, y: u32) -> [u8; 4] {
    let start = ((y * width + x) * 4) as usize;
    rgba[start..start + 4].try_into().unwrap()
}

/// Writes a read-only PDF. Object 1 must be the catalog.
fn write_pdf(name: &str, objects: &[String], trailer: &str) -> PathBuf {
    let mut pdf = String::from("%PDF-1.7\n");
    let mut xref = format!("xref\n0 {}\n0000000000 65535 f \n", objects.len() + 1);
    for (index, object) in objects.iter().enumerate() {
        xref += &format!("{:010} 00000 n \n", pdf.len());
        pdf += &format!("{} 0 obj\n{object}\nendobj\n", index + 1);
    }
    let start = pdf.len();
    pdf += &format!(
        "{xref}trailer\n<< /Size {} /Root 1 0 R {trailer} >>\nstartxref\n{start}\n%%EOF\n",
        objects.len() + 1
    );
    write_file(name, pdf.as_bytes())
}

fn set_read_only(path: &Path, value: bool) -> std::io::Result<()> {
    let mut permissions = fs::metadata(path)?.permissions();
    permissions.set_readonly(value);
    fs::set_permissions(path, permissions)
}

fn write_file(name: &str, content: &[u8]) -> PathBuf {
    let path = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    // Windows does not delete a read-only file.
    #[cfg(windows)]
    let _ = set_read_only(&path, false);
    let _ = fs::remove_file(&path);
    fs::write(&path, content).unwrap();
    set_read_only(&path, true).unwrap();
    path
}

fn stream(dictionary: &str, content: &str) -> String {
    format!(
        "<< {dictionary} /Length {} >>\nstream\n{content}\nendstream",
        content.len()
    )
}

/// Page 0: 200 x 100, a red box, curves, text and a green annotation.
/// Page 1: the same size rotated by 90 degrees, blue in the PDF's lower left.
/// Page 2: a 100 x 60 crop box, blue in the lower left of the crop.
/// Page 3: missing from the file.
fn sample(name: &str) -> PathBuf {
    let page = |extra: &str| format!("<< /Type /Page /Parent 2 0 R {extra} >>");
    let objects = [
        "<< /Type /Catalog /Pages 2 0 R >>".into(),
        "<< /Type /Pages /Count 4 /MediaBox [0 0 200 100] \
         /Kids [3 0 R 4 0 R 5 0 R 99 0 R] >>"
            .into(),
        page("/Contents 6 0 R /Resources << /Font << /F 7 0 R >> >> /Annots [8 0 R]"),
        page("/Contents 10 0 R /Rotate 90"),
        page("/Contents 11 0 R /CropBox [50 20 150 80]"),
        stream(
            "",
            "1 0 0 rg 10 60 30 20 re f \
             0 0 0 RG 0.7 w 5 5 m 60 95 140 5 195 95 c S 0 0 m 200 100 l S \
             0 g BT /F 11 Tf 20 40 Td (Adjacent tiles must join) Tj ET",
        ),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>".into(),
        "<< /Type /Annot /Subtype /Square /F 4 /Rect [150 10 190 30] /AP << /N 9 0 R >> >>".into(),
        stream(
            "/Type /XObject /Subtype /Form /BBox [0 0 40 20]",
            "0 1 0 rg 0 0 40 20 re f",
        ),
        stream("", "0 0 1 rg 0 0 20 10 re f"),
        stream("", "0 0 1 rg 50 20 20 10 re f 1 0 0 rg 0 0 50 100 re f"),
    ];
    write_pdf(name, &objects, "")
}

#[test]
fn page_sizes_follow_rotation_and_crop_box() {
    let size = |width, height| PageSize { width, height };
    let pages = Worker::start().open(&sample("sizes.pdf")).unwrap();
    assert_eq!(
        pages,
        [
            size(200.0, 100.0),
            size(100.0, 200.0),
            size(100.0, 60.0),
            size(612.0, 792.0)
        ]
    );
}

#[test]
fn known_pages_render_expected_pixels() {
    let mut worker = Worker::start();
    worker.open(&sample("pixels.pdf")).unwrap();

    let page = worker.render(tile(0, 2000, 0, 0, 400, 200)).unwrap();
    assert_eq!(pixel(&page, 400, 50, 60), RED);
    assert_eq!(pixel(&page, 400, 340, 160), GREEN);
    assert_eq!(pixel(&page, 400, 200, 10), WHITE);
    assert!(page.chunks(4).all(|p| p[3] == 255));

    let rotated = worker.render(tile(1, 1000, 0, 0, 100, 200)).unwrap();
    assert_eq!(pixel(&rotated, 100, 5, 15), BLUE);
    assert_eq!(pixel(&rotated, 100, 15, 5), WHITE);
    assert_eq!(pixel(&rotated, 100, 5, 195), WHITE);

    let cropped = worker.render(tile(2, 1000, 0, 0, 100, 60)).unwrap();
    assert_eq!(pixel(&cropped, 100, 1, 58), BLUE);
    assert_eq!(pixel(&cropped, 100, 18, 52), BLUE);
    assert_eq!(pixel(&cropped, 100, 1, 45), WHITE);
}

/// Compares tiles of 37 x 41 pixels with one render of the whole page.
fn check_joins(worker: &mut Worker, size: PageSize, page: TileKey, tolerance: u8) {
    let size = page.rotation.size(size);
    let width = (f64::from(size.width) * page.scale()).ceil() as u32;
    let height = (f64::from(size.height) * page.scale()).ceil() as u32;
    let full = TileKey {
        width,
        height,
        ..page
    };
    let full = worker.render(full).unwrap();
    for y in (0..height).step_by(41) {
        for x in (0..width).step_by(37) {
            let key = TileKey {
                x,
                y,
                width: 37.min(width - x),
                height: 41.min(height - y),
                ..page
            };
            let part = worker.render(key).unwrap();
            for (row, pixels) in part.chunks((key.width * 4) as usize).enumerate() {
                let start = (((y + row as u32) * width + x) * 4) as usize;
                assert!(
                    pixels
                        .iter()
                        .zip(&full[start..])
                        .all(|(a, b)| a.abs_diff(*b) <= tolerance),
                    "row {row} of {key:?}"
                );
            }
        }
    }
}

#[test]
fn tiles_join_into_the_full_page() {
    let mut worker = Worker::start();
    let sizes = worker.open(&sample("tiles.pdf")).unwrap();
    for (page, size) in sizes[..3].iter().enumerate() {
        for scale_milli in [1000, 1337, 2500] {
            for turns in 0..4 {
                let mut key = tile(page as u32, scale_milli, 0, 0, 0, 0);
                key.rotation = Rotation::new(turns);
                // PDFium's float rounding may differ by one level.
                check_joins(&mut worker, *size, key, 1);
            }
        }
        // Night colors shift a pixel by up to three times that level.
        let mut key = tile(page as u32, 1337, 0, 0, 0, 0);
        key.rotation = Rotation::new(1);
        key.colors = Colors::Night;
        check_joins(&mut worker, *size, key, 3);
    }
}

#[test]
fn turned_pages_equal_the_turned_picture() {
    let mut worker = Worker::start();
    let sizes = worker.open(&sample("turns.pdf")).unwrap();
    for (page, size) in sizes[..3].iter().enumerate() {
        let (width, height) = (size.width as u32 * 2, size.height as u32 * 2);
        let upright = worker
            .render(tile(page as u32, 2000, 0, 0, width, height))
            .unwrap();
        for turns in 1..4 {
            let mut key = tile(page as u32, 2000, 0, 0, width, height);
            key.rotation = Rotation::new(turns);
            if turns % 2 == 1 {
                (key.width, key.height) = (height, width);
            }
            let turned = worker.render(key).unwrap();
            let mut different = 0;
            for y in 0..height {
                for x in 0..width {
                    let (tx, ty) = match turns {
                        1 => (height - 1 - y, x),
                        2 => (width - 1 - x, height - 1 - y),
                        _ => (y, width - 1 - x),
                    };
                    let expected = pixel(&upright, width, x, y);
                    let found = pixel(&turned, key.width, tx, ty);
                    let limit = if page == 0 { 64 } else { 0 };
                    let close = |(a, b): (&u8, u8)| a.abs_diff(b) <= limit;
                    different += u32::from(!expected.iter().zip(found).all(close));
                }
            }
            // Text and thin lines are smoothed for each direction.
            let limit = if page == 0 { width * height / 100 } else { 0 };
            assert!(different <= limit, "{different} on {page}, {turns} turns");
        }
    }
}

#[test]
fn unusable_files_report_why() {
    let mut worker = Worker::start();

    let missing = worker.open(Path::new("/nonexistent.pdf"));
    assert!(matches!(missing, Err(OpenError::Unreadable(_))));
    let directory = worker.open(Path::new(env!("CARGO_TARGET_TMPDIR")));
    assert!(matches!(directory, Err(OpenError::Unreadable(_))));

    for content in ["", "This is not a PDF.", "%PDF-1.7\n1 0 obj\n<<"] {
        let malformed = worker.open(&write_file("malformed.pdf", content.as_bytes()));
        assert!(matches!(malformed, Err(OpenError::Malformed(_))));
    }

    // The empty password does not match these made-up key entries.
    let key = "41".repeat(32);
    let protected = write_pdf(
        "protected.pdf",
        &[
            "<< /Type /Catalog /Pages 2 0 R >>".into(),
            "<< /Type /Pages /Count 1 /MediaBox [0 0 9 9] /Kids [3 0 R] >>".into(),
            "<< /Type /Page /Parent 2 0 R >>".into(),
            format!("<< /Filter /Standard /V 1 /R 2 /P -4 /O <{key}> /U <{key}> >>"),
        ],
        "/Encrypt 4 0 R /ID [<00> <00>]",
    );
    assert_eq!(worker.open(&protected), Err(OpenError::PasswordRequired));

    assert!(worker.open(&sample("after-failures.pdf")).is_ok());
}

#[test]
fn invalid_renders_fail_and_the_worker_continues() {
    let mut worker = Worker::start();
    let good = tile(0, 1000, 0, 0, 200, 100);
    assert_eq!(worker.render(good), Err("unknown document".into()));

    let path = sample("invalid.pdf");
    worker.open(&path).unwrap();
    for bad in [
        tile(4, 1000, 0, 0, 10, 10),
        tile(u32::MAX, 1000, 0, 0, 10, 10),
        tile(3, 1000, 0, 0, 10, 10),
        tile(0, 1000, 0, 0, 0, 10),
        tile(0, 1000, 0, 0, 201, 100),
        tile(0, 1000, 200, 0, 1, 1),
        tile(0, 1000, u32::MAX, u32::MAX, u32::MAX, u32::MAX),
        tile(0, 0, 0, 0, 1, 1),
        tile(0, u32::MAX, 0, 0, u32::MAX, u32::MAX),
        tile(0, 100_000, 0, 0, 20_000, 10_000),
        tile(0, 200_000_000, 0, 0, 1, 16_000_000),
    ] {
        assert!(worker.render(bad).is_err(), "{bad:?}");
    }
    assert!(worker.render(good).is_ok());

    worker.open_revision(&path, Revision(2)).unwrap();
    assert_eq!(worker.render(good), Err("stale revision".into()));

    worker.send(&ToWorker::Close { document: DOCUMENT });
    assert_eq!(worker.render(good), Err("unknown document".into()));
}

#[test]
fn every_render_is_answered_once_when_cancelled() {
    let mut worker = Worker::start();
    worker.open(&sample("cancel.pdf")).unwrap();
    // The first render is large, so the rest is still queued behind it.
    let mut batch = Vec::new();
    let mut add = |message| write_message(&mut batch, &message).unwrap();
    let render = |id, tile| ToWorker::Render {
        request: RequestId(id),
        tile,
    };
    let cancel = |id| ToWorker::Cancel {
        request: RequestId(id),
    };
    add(render(0, tile(0, 25_000, 0, 0, 5000, 2500)));
    for id in 1..=5 {
        add(render(id, tile(0, 1000, 0, 0, 20, 20)));
    }
    for id in [2, 4, 4, 99] {
        add(cancel(id));
    }
    worker.stdin.as_mut().unwrap().write_all(&batch).unwrap();

    let mut rendered = Vec::new();
    let mut dropped = Vec::new();
    for _ in 0..6 {
        match worker.receive() {
            FromWorker::Rendered { request, .. } => rendered.push(request.0),
            FromWorker::Dropped { request } => dropped.push(request.0),
            other => panic!("unexpected reply: {other:?}"),
        }
    }
    dropped.sort();
    assert_eq!(rendered, [0, 1, 3, 5]);
    assert_eq!(dropped, [2, 4]);

    // Cancelling finished work adds no answer.
    worker.send(&cancel(1));
    assert!(worker.render(tile(0, 1000, 0, 0, 20, 20)).is_ok());
}

#[test]
fn worker_exits_when_stdin_closes() {
    let mut worker = Worker::start();
    worker.open(&sample("eof.pdf")).unwrap();
    worker.stdin = None;
    assert!(worker.child.wait().unwrap().success());
    assert_eq!(
        read_message::<FromWorker>(&mut worker.stdout).unwrap(),
        None
    );
}

#[test]
fn undecodable_message_ends_the_worker_with_an_error() {
    let mut worker = Worker::start();
    let stdin = worker.stdin.as_mut().unwrap();
    stdin.write_all(&[1, 0, 0, 0, 200]).unwrap();
    assert_eq!(worker.child.wait().unwrap().code(), Some(1));
}

#[test]
fn the_source_file_is_unchanged() {
    let path = sample("unchanged.pdf");
    let before = fs::read(&path).unwrap();
    let modified = fs::metadata(&path).unwrap().modified().unwrap();
    let mut worker = Worker::start();
    worker.open(&path).unwrap();
    for page in 0..3 {
        worker.render(tile(page, 1000, 0, 0, 100, 60)).unwrap();
    }
    worker.stdin = None;
    worker.child.wait().unwrap();
    assert!(fs::read(&path).unwrap() == before);
    assert_eq!(fs::metadata(&path).unwrap().modified().unwrap(), modified);
}

/// Six pages for text, links and the outline.
/// Page 0: 200 x 100 with text and links. Page 1: rotated by 90 degrees.
/// Page 2: a crop box of 100 x 60. Page 3: no text. Page 4: the last text.
/// Page 5: missing from the file.
fn book(name: &str) -> PathBuf {
    let page = |extra: &str| {
        format!("<< /Type /Page /Parent 2 0 R /Resources << /Font << /F 3 0 R >> >> {extra} >>")
    };
    let text = |x: i32, y: i32, text: &str| format!("BT /F 10 Tf {x} {y} Td ({text}) Tj ET ");
    let link = |rect: &str, extra: &str| {
        format!("<< /Type /Annot /Subtype /Link /Rect [{rect}] {extra} >>")
    };
    let item = |title: &str, extra: &str| format!("<< /Title {title} /Parent 10 0 R {extra} >>");
    let objects = [
        // 1
        "<< /Type /Catalog /Pages 2 0 R /Outlines 10 0 R /PageLabels << /Nums \
         [0 << /S /r >> 2 << /S /D /P (A-) >> 4 << /P (End\\nnote) >>] >> >>"
            .into(),
        "<< /Type /Pages /Count 6 /MediaBox [0 0 200 100] \
         /Kids [4 0 R 5 0 R 6 0 R 7 0 R 8 0 R 99 0 R] >>"
            .into(),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>".into(),
        page(
            "/Contents 20 0 R /Annots [30 0 R 31 0 R 32 0 R 33 0 R 34 0 R 35 0 R 36 0 R 37 0 R 98 0 R]",
        ),
        page("/Contents 21 0 R /Rotate 90"),
        page("/Contents 22 0 R /CropBox [50 20 150 80]"),
        page("/Contents 23 0 R"),
        page("/Contents 24 0 R"),
        "null".into(),
        // 10
        "<< /Type /Outlines /First 11 0 R /Last 14 0 R /Count 4 >>".into(),
        item(
            "(First\\r\\n  chapter)",
            "/Next 14 0 R /First 12 0 R /Last 13 0 R /Count 2 /Dest [4 0 R /XYZ 0 70 0]",
        ),
        "<< /Title <FEFF0053006500E700E3006F> /Parent 11 0 R /Next 13 0 R /First 15 0 R \
         /Last 15 0 R /A << /S /GoTo /D [5 0 R /XYZ 30 40 null] >> >>"
            .into(),
        // Its next item is its parent.
        "<< /Title (Loop) /Parent 11 0 R /Next 11 0 R /Dest [6 0 R /FitH 75] >>".into(),
        item(
            "(Site)",
            "/Next 16 0 R /A << /S /URI /URI (https://example.com) >>",
        ),
        "<< /Title (Deep) /Parent 12 0 R /Dest [5 0 R /FitH 40] >>".into(),
        item(
            "(Other file)",
            "/Next 17 0 R /A << /S /GoToR /F (other.pdf) /D [0 /XYZ 0 70 0] >>",
        ),
        item("(Fit)", "/Next 18 0 R /Dest [6 0 R /Fit]"),
        item("(Box)", "/Dest [5 0 R /FitR 20 10 90 60]"),
        "null".into(),
        // 20
        stream(
            "",
            &[
                text(10, 80, "Deep residual learn-"),
                text(10, 68, "ing for A\\307\\303O, see"),
                text(10, 56, "Figure 4 on the next page"),
            ]
            .concat(),
        ),
        stream("", &text(20, 40, "Turned residual text")),
        stream(
            "",
            &[
                text(60, 40, "cropped residual"),
                text(0, 5, "hidden residual"),
            ]
            .concat(),
        ),
        stream("", "0 0 1 rg 0 0 20 10 re f"),
        stream("", &text(10, 50, "Residual, at last: a\\347\\343o")),
        "null".into(),
        "null".into(),
        "null".into(),
        "null".into(),
        "null".into(),
        // 30
        "<< /Type /Annot /Subtype /Square /Rect [150 10 190 30] >>".into(),
        link("9 54 50 66", "/Dest [6 0 R /XYZ 60 70 null]"),
        link("60 54 80 66", "/A << /S /URI /URI (https://example.com) >>"),
        link(
            "60 54 80 66",
            "/A << /S /JavaScript /JS (app.alert\\(1\\)) >>",
        ),
        link("60 54 80 66", "/A << /S /URI /URI (file:///etc/passwd) >>"),
        link("60 54 80 66", "/A << /S /Launch /F (/bin/true) >>"),
        link("10 100 -20 90", "/A << /S /GoTo /D [8 0 R /Fit] >>"),
        link("60 54 80 66", "/Dest [97 0 R /Fit]"),
    ];
    write_pdf(name, &objects, "")
}

/// Pages that all show the same line of text.
fn repeated(name: &str, pages: usize, text: &str) -> PathBuf {
    let kids = "5 0 R ".repeat(pages);
    let objects = [
        "<< /Type /Catalog /Pages 2 0 R >>".into(),
        format!("<< /Type /Pages /Count {pages} /MediaBox [0 0 200 100] /Kids [{kids}] >>"),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>".into(),
        stream("", &format!("BT /F 1 Tf 5 50 Td ({text}) Tj ET")),
        "<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /Font << /F 3 0 R >> >> >>"
            .into(),
    ];
    write_pdf(name, &objects, "")
}

const OUTLINE: ToWorker = ToWorker::Outline {
    document: DOCUMENT,
    revision: REVISION,
};

fn links(page: u32) -> ToWorker {
    ToWorker::Links {
        document: DOCUMENT,
        revision: REVISION,
        page,
    }
}

fn search(request: u64, query: &str, first_page: u32) -> ToWorker {
    ToWorker::Search {
        request: RequestId(request),
        document: DOCUMENT,
        revision: REVISION,
        query: query.into(),
        first_page,
    }
}

fn done(request: u64, pages_without_text: u32, limited: bool) -> FromWorker {
    FromWorker::SearchDone {
        request: RequestId(request),
        pages_without_text,
        limited,
    }
}

fn no_outline(revision: Revision) -> FromWorker {
    FromWorker::Outline {
        document: DOCUMENT,
        revision,
        items: vec![],
        labels: vec![],
    }
}

fn no_links(revision: Revision, page: u32) -> FromWorker {
    FromWorker::Links {
        document: DOCUMENT,
        revision,
        page,
        links: vec![],
    }
}

/// Matches by page, in the order received, until the expected `SearchDone`.
fn found(worker: &mut Worker, request: u64, end: FromWorker) -> Vec<(u32, Vec<Match>)> {
    let mut pages = Vec::new();
    loop {
        match worker.receive() {
            FromWorker::Found {
                request: RequestId(r),
                page,
                matches,
            } if r == request => pages.push((page, matches)),
            other => {
                assert_eq!(other, end);
                return pages;
            }
        }
    }
}

fn assert_rect(rect: PageRect, expected: [f32; 4]) {
    let found = [rect.left, rect.top, rect.right, rect.bottom];
    let near = |(a, b): (&f32, f32)| (a - b).abs() < 1.5;
    assert!(found.iter().zip(expected).all(near), "{found:?}");
}

#[test]
fn the_outline_is_flat_and_survives_loops() {
    let mut worker = Worker::start();
    worker.open(&book("outline.pdf")).unwrap();
    worker.send(&OUTLINE);
    let item = |title: &str, depth, destination: Option<(u32, Option<f32>)>| OutlineItem {
        title: title.into(),
        depth,
        destination: destination.map(|(page, top)| Destination { page, top }),
    };
    let items = vec![
        item("First chapter", 0, Some((0, Some(30.0)))),
        // On the turned page the distance from the top is the PDF's x.
        item("Seção", 1, Some((1, Some(30.0)))),
        item("Deep", 2, Some((1, None))),
        // The crop box starts 5 points above.
        item("Loop", 1, Some((2, Some(5.0)))),
        item("Site", 0, None),
        item("Other file", 0, None),
        item("Fit", 0, Some((2, None))),
        item("Box", 0, Some((1, Some(20.0)))),
    ];
    let labels = ["i", "ii", "A-1", "A-2", "End note", "End note"];
    assert_eq!(
        worker.receive(),
        FromWorker::Outline {
            document: DOCUMENT,
            revision: REVISION,
            items,
            labels: labels.map(String::from).to_vec(),
        }
    );

    worker.open(&sample("no-outline.pdf")).unwrap();
    worker.send(&OUTLINE);
    assert_eq!(worker.receive(), no_outline(REVISION));
}

#[test]
fn a_huge_outline_is_cut() {
    let mut objects = vec![
        "<< /Type /Catalog /Pages 2 0 R /Outlines 4 0 R >>".into(),
        "<< /Type /Pages /Count 1 /MediaBox [0 0 9 9] /Kids [3 0 R] >>".into(),
        "<< /Type /Page /Parent 2 0 R >>".into(),
        "<< /First 5 0 R >>".into(),
    ];
    for number in 5..12_000 {
        let title = "x".repeat(400);
        objects.push(format!("<< /Title ({title}) /First {} 0 R >>", number + 1));
    }
    let mut worker = Worker::start();
    worker
        .open(&write_pdf("deep-outline.pdf", &objects, ""))
        .unwrap();
    worker.send(&OUTLINE);
    let FromWorker::Outline { items, .. } = worker.receive() else {
        panic!("no outline");
    };
    assert_eq!(items.len(), 10_000);
    assert_eq!(items[9_999].depth, 9_999);
    assert_eq!(items[0].title.len(), 300);
}

#[test]
fn only_links_to_pages_and_to_the_web_are_reported() {
    let mut worker = Worker::start();
    worker.open(&book("links.pdf")).unwrap();
    worker.send(&links(0));
    let FromWorker::Links { page: 0, links, .. } = worker.receive() else {
        panic!("no links");
    };
    let rect = |left, top, right, bottom| PageRect {
        left,
        top,
        right,
        bottom,
    };
    let expected = [
        Link {
            rect: rect(9.0, 34.0, 50.0, 46.0),
            target: LinkTarget::Page(Destination {
                page: 2,
                top: Some(10.0),
            }),
            text: "Figure 4".into(),
        },
        Link {
            rect: rect(60.0, 34.0, 80.0, 46.0),
            target: LinkTarget::Web("https://example.com".into()),
            text: "the".into(),
        },
        // Only the part of the rectangle on the page.
        Link {
            rect: rect(0.0, 0.0, 10.0, 10.0),
            target: LinkTarget::Page(Destination { page: 4, top: None }),
            text: String::new(),
        },
    ];
    assert_eq!(links, expected);

    for page in [1, 5, 6, u32::MAX] {
        worker.send(&self::links(page));
        assert_eq!(worker.receive(), no_links(REVISION, page));
    }
}

#[test]
fn a_search_wraps_and_reports_places() {
    let mut worker = Worker::start();
    worker.open(&book("search.pdf")).unwrap();
    worker.send(&search(1, " RESIDUAL ", 2));
    let pages = found(&mut worker, 1, done(1, 2, false));
    let order: Vec<_> = pages.iter().map(|(page, m)| (*page, m.len())).collect();
    // "hidden residual" on page 2 is outside the crop box.
    assert_eq!(order, [(2, 1), (4, 1), (0, 1), (1, 1)]);
    assert_rect(pages[0].1[0].rects[0], [49.0, 31.0, 84.0, 42.0]);
    assert_rect(pages[2].1[0].rects[0], [37.0, 11.0, 72.0, 22.0]);
    assert_rect(pages[3].1[0].rects[0], [38.0, 54.5, 49.0, 89.5]);

    worker.send(&search(2, "residual Learning", 0));
    let pages = found(&mut worker, 2, done(2, 2, false));
    let [(0, matches)] = &pages[..] else {
        panic!("{pages:?}");
    };
    assert_eq!(matches[0].before, "Deep ");
    assert_eq!(matches[0].text, "residual learning");
    assert_eq!(matches[0].after, " for AÇÃO, see Figure 4 on the next page");
    assert_eq!(matches[0].rects.len(), 2);
    assert_rect(matches[0].rects[0], [37.0, 11.0, 100.0, 22.0]);
    assert_rect(matches[0].rects[1], [10.0, 23.0, 23.0, 34.0]);

    for (request, query) in [(3, "ação"), (4, "AÇÃO"), (5, "ac\u{327}a\u{303}o")] {
        worker.send(&search(request, query, 0));
        let pages = found(&mut worker, request, done(request, 2, false));
        let texts: Vec<_> = pages.iter().map(|(_, m)| m[0].text.as_str()).collect();
        assert_eq!(texts, ["AÇÃO", "ação"]);
    }
    worker.send(&search(6, "see figure 4", u32::MAX));
    assert_eq!(found(&mut worker, 6, done(6, 2, false)).len(), 1);

    for (request, query) in [(7, ""), (8, " \n")] {
        worker.send(&search(request, query, 0));
        assert_eq!(worker.receive(), done(request, 0, false));
    }
}

#[test]
fn a_search_stops_after_the_most_matches() {
    let mut worker = Worker::start();
    let text = "to ".repeat(100);
    for (pages, limited) in [(50, false), (51, true)] {
        let path = repeated("limit.pdf", pages, &text);
        worker.open(&path).unwrap();
        worker.send(&search(1, "to", 7));
        let found = found(&mut worker, 1, done(1, 0, limited));
        let count: usize = found.iter().map(|(_, m)| m.len()).sum();
        assert_eq!(count, MAX_MATCHES);
    }
}

#[test]
fn stale_and_unknown_documents_get_empty_answers() {
    let mut worker = Worker::start();
    let check = |worker: &mut Worker| {
        worker.send(&OUTLINE);
        assert_eq!(worker.receive(), no_outline(REVISION));
        worker.send(&links(0));
        assert_eq!(worker.receive(), no_links(REVISION, 0));
        worker.send(&search(1, "residual", 0));
        assert_eq!(worker.receive(), done(1, 0, false));
    };
    check(&mut worker);
    worker
        .open_revision(&book("stale.pdf"), Revision(2))
        .unwrap();
    check(&mut worker);
    worker.send(&ToWorker::Close { document: DOCUMENT });
    check(&mut worker);
}

fn render(request: u64, tile: TileKey) -> ToWorker {
    ToWorker::Render {
        request: RequestId(request),
        tile,
    }
}

/// Sends messages behind a slow render, so that they wait together.
fn send_together(worker: &mut Worker, messages: &[ToWorker]) {
    let mut batch = Vec::new();
    write_message(&mut batch, &render(0, tile(0, 25_000, 0, 0, 5000, 2500))).unwrap();
    for message in messages {
        write_message(&mut batch, message).unwrap();
    }
    worker.stdin.as_mut().unwrap().write_all(&batch).unwrap();
    let first = worker.receive();
    assert!(matches!(first, FromWorker::Rendered { request, .. } if request == RequestId(0)));
}

#[test]
fn renders_overtake_background_work() {
    let mut worker = Worker::start();
    worker.open(&book("order.pdf")).unwrap();
    let small = tile(0, 1000, 0, 0, 20, 20);
    let messages = [
        search(1, "residual", 0),
        links(3),
        render(2, small),
        OUTLINE,
        render(3, small),
    ];
    send_together(&mut worker, &messages);
    for id in [2, 3] {
        let reply = worker.receive();
        assert!(matches!(reply, FromWorker::Rendered { request, .. } if request.0 == id));
    }
    // Background jobs take turns.
    assert!(matches!(
        worker.receive(),
        FromWorker::Found { page: 0, .. }
    ));
    assert_eq!(worker.receive(), no_links(REVISION, 3));
    let (mut searches, mut outlines) = (0, 0);
    for _ in 0..5 {
        match worker.receive() {
            FromWorker::Found { .. } => {}
            FromWorker::SearchDone { .. } => searches += 1,
            FromWorker::Outline { items, .. } => outlines += items.len(),
            other => panic!("unexpected reply: {other:?}"),
        }
    }
    assert_eq!((searches, outlines), (1, 8));
}

#[test]
fn a_render_does_not_wait_for_a_long_search() {
    let mut worker = Worker::start();
    worker.open(&repeated("long.pdf", 5000, "word")).unwrap();
    worker.send(&search(1, "word", 0));
    assert!(matches!(
        worker.receive(),
        FromWorker::Found { page: 0, .. }
    ));
    worker.send(&render(2, tile(0, 1000, 0, 0, 20, 20)));
    let mut before = 1;
    while let FromWorker::Found { .. } = worker.receive() {
        before += 1;
    }
    let rest = found(&mut worker, 1, done(1, 0, false));
    assert_eq!(before + rest.len(), 5000);
    assert!(!rest.is_empty());
}

#[test]
fn replaced_and_stopped_searches_are_silent() {
    let mut worker = Worker::start();
    worker.open(&repeated("replace.pdf", 5000, "word")).unwrap();
    let stop = |id| ToWorker::StopSearch {
        request: RequestId(id),
    };
    send_together(
        &mut worker,
        &[search(1, "word", 0), search(2, "none", 0), stop(1)],
    );
    assert_eq!(worker.receive(), done(2, 0, false));

    worker.send(&search(3, "word", 0));
    assert!(matches!(worker.receive(), FromWorker::Found { .. }));
    worker.send(&search(4, "none", 0));
    let mut pages = 1;
    loop {
        match worker.receive() {
            FromWorker::Found { request, .. } if request.0 == 3 => pages += 1,
            other => {
                assert_eq!(other, done(4, 0, false));
                break;
            }
        }
    }
    assert!(pages < 5000);

    worker.send(&search(5, "word", 0));
    assert!(matches!(worker.receive(), FromWorker::Found { .. }));
    worker.send(&stop(5));
    worker.send(&links(0));
    while let FromWorker::Found { .. } = worker.receive() {}
    assert!(worker.render(tile(0, 1000, 0, 0, 20, 20)).is_ok());
}

#[test]
fn closing_or_reopening_ends_a_search_once() {
    let mut worker = Worker::start();
    let path = repeated("close.pdf", 5000, "word");
    worker.open(&path).unwrap();
    worker.send(&search(1, "word", 0));
    assert!(matches!(worker.receive(), FromWorker::Found { .. }));
    worker.send(&ToWorker::Close { document: DOCUMENT });
    assert!(found(&mut worker, 1, done(1, 0, false)).len() < 4999);

    worker.open(&path).unwrap();
    let open = ToWorker::Open {
        document: DOCUMENT,
        revision: Revision(2),
        path,
        password: None,
    };
    send_together(&mut worker, &[search(2, "word", 0), OUTLINE, open]);
    assert!(matches!(worker.receive(), FromWorker::Opened { .. }));
    assert_eq!(worker.receive(), done(2, 0, false));
    assert_eq!(worker.receive(), no_outline(REVISION));
    assert!(worker.render(tile(0, 1000, 0, 0, 20, 20)).is_err());
}

#[test]
fn night_pages_are_dark_and_keep_hues() {
    let mut worker = Worker::start();
    worker.open(&sample("night.pdf")).unwrap();
    let mut key = tile(0, 2000, 0, 0, 400, 200);
    key.colors = Colors::Night;
    let page = worker.render(key).unwrap();
    assert_eq!(pixel(&page, 400, 200, 10), [26, 26, 26, 255]);
    assert_eq!(pixel(&page, 400, 50, 60), [230, 108, 108, 255]);
    assert_eq!(pixel(&page, 400, 340, 160), [26, 195, 26, 255]);
    // The darkest text becomes the lightest pixel.
    let lightest = page.chunks(4).map(|p| p[2]).max();
    assert!(lightest > Some(200), "{lightest:?}");
    assert!(page.chunks(4).all(|p| p[3] == 255));
}

#[test]
fn a_whole_page_renders_as_a_thumbnail() {
    let mut worker = Worker::start();
    worker.open(&sample("thumbnail.pdf")).unwrap();
    let mut key = tile(0, 150, 0, 0, 30, 15);
    let page = worker.render(key).unwrap();
    assert_eq!(pixel(&page, 30, 3, 4), RED);
    key.rotation = Rotation::new(1);
    (key.width, key.height) = (15, 30);
    let turned = worker.render(key).unwrap();
    assert_eq!(pixel(&turned, 15, 10, 3), RED);
}

#[test]
fn too_many_label_bytes_are_dropped_and_the_worker_continues() {
    let prefix = "D83DDE00".repeat(32);
    let objects = [
        format!(
            "<< /Type /Catalog /Pages 2 0 R /PageLabels << /Nums [0 << /P <FEFF{prefix}> >>] >> >>"
        ),
        "<< /Type /Pages /Count 600000 /Kids [3 0 R] >>".into(),
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>".into(),
    ];
    let mut worker = Worker::start();
    worker
        .open(&write_pdf("labels-huge.pdf", &objects, ""))
        .unwrap();
    worker.send(&OUTLINE);
    assert_eq!(worker.receive(), no_outline(REVISION));
    assert!(worker.render(tile(0, 1000, 0, 0, 20, 20)).is_ok());
}

#[test]
fn a_render_does_not_wait_for_the_text_of_many_links() {
    let line = "word ".repeat(1000);
    let text: String = (0..10)
        .map(|n| format!("BT /F 1 Tf 5 {} Td ({line}) Tj ET\n", 5 + n * 5))
        .collect();
    let links: String = (0..200)
        .map(|n| {
            let x = 5 + n % 7;
            format!("<< /Subtype /Link /Rect [{x} 50 60 51.5] /Dest [5 0 R /Fit] >> ")
        })
        .collect();
    let objects = [
        "<< /Type /Catalog /Pages 2 0 R >>".into(),
        "<< /Type /Pages /Count 1 /MediaBox [0 0 200 100] /Kids [5 0 R] >>".into(),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>".into(),
        stream("", &text),
        format!(
            "<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Annots [{links}]
            /Resources << /Font << /F 3 0 R >> >> >>"
        ),
    ];
    let mut worker = Worker::start();
    worker
        .open(&write_pdf("links-many.pdf", &objects, ""))
        .unwrap();
    worker.send(&self::links(0));
    std::thread::sleep(std::time::Duration::from_millis(30));
    worker.send(&render(2, tile(0, 1000, 0, 0, 20, 20)));
    assert!(matches!(worker.receive(), FromWorker::Rendered { .. }));
    let FromWorker::Links { links, .. } = worker.receive() else {
        panic!("no links");
    };
    assert_eq!(links.len(), 200);
    assert!(links.iter().all(|link| link.text.contains("word")));
}

#[test]
fn the_text_of_a_page_has_places_and_lines() {
    let mut worker = Worker::start();
    worker.open(&book("glyphs.pdf")).unwrap();
    let mut glyphs = |page| {
        worker.send(&ToWorker::Text {
            document: DOCUMENT,
            revision: REVISION,
            page,
        });
        match worker.receive() {
            FromWorker::Text {
                page: p, glyphs, ..
            } if p == page => glyphs,
            other => panic!("unexpected reply: {other:?}"),
        }
    };
    let first = glyphs(0);
    let text = selection::text(&first, 0..first.len());
    assert_eq!(
        text.trim_end(),
        "Deep residual learning for A\u{c7}\u{c3}O, see\nFigure 4 on the next page"
    );
    // The baseline of "Figure" is 44 points from the top.
    let caret = selection::caret_at(&first, 9.0, 42.0).unwrap();
    assert_eq!(selection::text(&first, caret..caret + 8), "Figure 4");
    let turned = glyphs(1);
    let rects = selection::rects(&turned, 0..6);
    assert_eq!(rects.len(), 1);
    assert!(rects[0].bottom - rects[0].top > rects[0].right - rects[0].left);
    // Text outside the crop box has no place.
    let cropped = glyphs(2);
    let place = |g: &&Glyph| g.rect.is_some();
    let shown: String = cropped.iter().filter(place).map(|g| g.char).collect();
    assert_eq!(shown, "croppedresidual");
    assert!(glyphs(3).is_empty());
    assert!(glyphs(5).is_empty());
}

#[test]
fn the_worker_names_the_document_before_it_reads_it() {
    let mut worker = Worker::start();
    for document in [DOCUMENT, DOCUMENT, DocumentId(2)] {
        worker.send(&ToWorker::Open {
            document,
            revision: REVISION,
            path: "/nonexistent.pdf".into(),
            password: None,
        });
    }
    let mut seen = Vec::new();
    for _ in 0..5 {
        seen.push(match worker.receive_any() {
            FromWorker::Working { document } => ("working", document),
            FromWorker::OpenFailed { document, .. } => ("answer", document),
            other => panic!("{other:?}"),
        });
    }
    let (one, two) = (DOCUMENT, DocumentId(2));
    assert_eq!(
        seen,
        [
            ("working", one),
            ("answer", one),
            ("answer", one),
            ("working", two),
            ("answer", two)
        ]
    );
}

#[test]
fn a_password_opens_a_protected_file() {
    // One page with "A protected page", written with `mutool clean -E aes-256`.
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/protected.pdf");
    let before = fs::read(&path).unwrap();
    let mut worker = Worker::start();
    let mut open = |password| worker.open_with(&path, REVISION, password);
    assert_eq!(open(None), Err(OpenError::PasswordRequired));
    for wrong in ["", "cafe", "caf\u{e9}\u{e9}"] {
        assert_eq!(open(Some(wrong)), Err(OpenError::WrongPassword));
    }
    assert_eq!(open(Some("caf\u{e9}")).unwrap().len(), 1);
    worker.send(&ToWorker::Text {
        document: DOCUMENT,
        revision: REVISION,
        page: 0,
    });
    let FromWorker::Text { glyphs, .. } = worker.receive() else {
        panic!("no text");
    };
    let text: String = glyphs.iter().map(|glyph| glyph.char).collect();
    assert!(text.contains("A protected page"), "{text}");
    assert_eq!(fs::read(&path).unwrap(), before);
}

#[test]
fn the_properties_name_the_content_and_the_file() {
    let objects = [
        "<< /Type /Catalog /Pages 2 0 R >>".into(),
        "<< /Type /Pages /Count 1 /MediaBox [0 0 200 100] /Kids [3 0 R] >>".into(),
        "<< /Type /Page /Parent 2 0 R >>".into(),
        "<< /Title (River\\nwater) /Author <FEFF004A006F00E3006F> /Producer (Test) \
         /CreationDate (D:20240115103000-03'00') >>"
            .into(),
    ];
    let path = write_pdf("properties.pdf", &objects, "/Info 4 0 R");
    let mut worker = Worker::start();
    worker.open(&path).unwrap();
    let ask = |revision| ToWorker::Properties {
        document: DOCUMENT,
        revision,
    };
    worker.send(&ask(REVISION));
    let FromWorker::Properties { properties, .. } = worker.receive() else {
        panic!("no properties");
    };
    assert_eq!(properties.title, "River water");
    assert_eq!(properties.author, "Jo\u{e3}o");
    assert_eq!((&*properties.subject, &*properties.producer), ("", "Test"));
    assert_eq!(properties.created, "D:20240115103000-03'00'");
    assert!(properties.version.starts_with("1."));
    assert_eq!(properties.file_size, fs::metadata(&path).unwrap().len());
    assert!(properties.file_modified.is_some());
    worker.send(&ask(Revision(9)));
    let FromWorker::Properties { properties, .. } = worker.receive() else {
        panic!("no properties");
    };
    assert_eq!(properties, Default::default());
}
