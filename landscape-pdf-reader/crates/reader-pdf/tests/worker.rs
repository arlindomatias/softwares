//! Drives the real worker binary over its stdin and stdout.

use std::fs::{self, Permissions};
use std::io::Write;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};

use reader_core::protocol::{
    FromWorker, OpenError, TileKey, ToWorker, read_message, write_message,
};
use reader_core::{DocumentId, PageSize, RequestId, Revision};

const LIBRARY: &str = concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../../vendor/pdfium/lib/libpdfium.so"
);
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
        self.send(&ToWorker::Open {
            document: DOCUMENT,
            revision,
            path: path.into(),
        });
        match self.receive() {
            FromWorker::Opened {
                document: DOCUMENT,
                revision: r,
                pages,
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

fn write_file(name: &str, content: &[u8]) -> PathBuf {
    let path = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = fs::remove_file(&path);
    fs::write(&path, content).unwrap();
    fs::set_permissions(&path, Permissions::from_mode(0o444)).unwrap();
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

#[test]
fn tiles_join_into_the_full_page() {
    let mut worker = Worker::start();
    let sizes = worker.open(&sample("tiles.pdf")).unwrap();
    for (page, size) in sizes[..3].iter().enumerate() {
        for scale_milli in [1000, 1337, 2500] {
            let page = page as u32;
            let scale = f64::from(scale_milli) / 1000.0;
            let width = (f64::from(size.width) * scale).ceil() as u32;
            let height = (f64::from(size.height) * scale).ceil() as u32;
            let full = worker
                .render(tile(page, scale_milli, 0, 0, width, height))
                .unwrap();
            for y in (0..height).step_by(41) {
                for x in (0..width).step_by(37) {
                    let key = tile(
                        page,
                        scale_milli,
                        x,
                        y,
                        37.min(width - x),
                        41.min(height - y),
                    );
                    let part = worker.render(key).unwrap();
                    for (row, pixels) in part.chunks((key.width * 4) as usize).enumerate() {
                        let start = (((y + row as u32) * width + x) * 4) as usize;
                        // PDFium's float rounding may differ by one level.
                        assert!(
                            pixels
                                .iter()
                                .zip(&full[start..])
                                .all(|(a, b)| a.abs_diff(*b) <= 1),
                            "row {row} of {key:?}"
                        );
                    }
                }
            }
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
