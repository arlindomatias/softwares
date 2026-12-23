//! The channel pair between the interface and the PDF worker.
//! `start_worker` runs the PDFium process. `start_fake` serves generated pages.

use std::collections::VecDeque;
use std::io::{self, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread;

use reader_core::PageSize;
use reader_core::protocol::{
    FromWorker, OpenError, TileKey, ToWorker, read_message, write_message,
};

pub struct Backend {
    pub sender: Sender<ToWorker>,
    pub receiver: Receiver<FromWorker>,
}

/// Starts the PDF worker process found in `folder`. Closing the sender ends it.
/// The receiver closes when the worker stops.
pub fn start_worker(folder: &Path) -> io::Result<Backend> {
    let worker = folder.join("reader-pdf-worker");
    if !worker.is_file() {
        return Err(io::Error::other(format!(
            "{} is missing. Run cargo build --workspace.",
            worker.display()
        )));
    }
    let library = find_library(folder)
        .ok_or_else(|| io::Error::other("PDFium is missing. Run scripts/fetch-pdfium.sh."))?;
    let mut child = Command::new(worker)
        .arg(library)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let (Some(mut input), Some(output)) = (child.stdin.take(), child.stdout.take()) else {
        return Err(io::Error::other("the worker has no pipes"));
    };

    let (sender, requests) = channel::<ToWorker>();
    let (answers, receiver) = channel();
    thread::spawn(move || {
        for message in requests {
            if write_message(&mut input, &message).is_err() {
                return;
            }
        }
    });
    thread::spawn(move || {
        let mut output = BufReader::new(output);
        loop {
            match read_message::<FromWorker>(&mut output) {
                Ok(Some(message)) => {
                    if answers.send(message).is_err() {
                        break;
                    }
                }
                Ok(None) => break,
                Err(error) => {
                    eprintln!("PDF worker: {error}");
                    break;
                }
            }
        }
        // A worker blocked on a full pipe would never exit by itself.
        drop(output);
        let _ = child.wait();
    });
    Ok(Backend { sender, receiver })
}

/// Beside the worker, or in the source tree that holds `target/<profile>`.
fn find_library(folder: &Path) -> Option<PathBuf> {
    let beside = folder.join("libpdfium.so");
    let vendored = folder
        .parent()
        .filter(|target| target.ends_with("target"))
        .map(|target| target.with_file_name("vendor/pdfium/lib/libpdfium.so"));
    std::iter::once(beside)
        .chain(vendored)
        .find(|path| path.is_file())
}

pub fn start_fake() -> Backend {
    let (sender, requests) = channel();
    let (answers, receiver) = channel();
    thread::spawn(move || serve(&requests, &answers));
    Backend { sender, receiver }
}

fn serve(requests: &Receiver<ToWorker>, answers: &Sender<FromWorker>) {
    let mut queue = VecDeque::new();
    loop {
        if queue.is_empty() {
            let Ok(message) = requests.recv() else { return };
            queue.push_back(message);
        }
        while let Ok(message) = requests.try_recv() {
            if let ToWorker::Cancel { request } = message {
                queue.retain(
                    |queued| !matches!(queued, ToWorker::Render { request: r, .. } if *r == request),
                );
                if answers.send(FromWorker::Dropped { request }).is_err() {
                    return;
                }
            } else {
                queue.push_back(message);
            }
        }
        let answer = match queue.pop_front() {
            Some(ToWorker::Open {
                document,
                revision,
                path,
            }) => match open(&path) {
                Ok(pages) => FromWorker::Opened {
                    document,
                    revision,
                    pages,
                },
                Err(error) => FromWorker::OpenFailed {
                    document,
                    revision,
                    error,
                },
            },
            Some(ToWorker::Render { request, tile }) => FromWorker::Rendered {
                request,
                tile,
                rgba: render(&tile),
            },
            Some(ToWorker::Cancel { request }) => FromWorker::Dropped { request },
            Some(ToWorker::Close { .. }) | None => continue,
        };
        if answers.send(answer).is_err() {
            return;
        }
    }
}

/// Twelve pages. Page 4 is landscape.
fn open(path: &Path) -> Result<Vec<PageSize>, OpenError> {
    if path.extension().is_none_or(|e| e != "pdf") {
        return Err(OpenError::Malformed("not a .pdf file".into()));
    }
    let mut pages = vec![
        PageSize {
            width: 612.0,
            height: 792.0,
        };
        12
    ];
    pages[3] = PageSize {
        width: 792.0,
        height: 612.0,
    };
    Ok(pages)
}

/// 3 by 5 pixel digits, one row per entry, most significant bit on the left.
const DIGITS: [[u8; 5]; 10] = [
    [7, 5, 5, 5, 7],
    [2, 6, 2, 2, 7],
    [7, 1, 7, 4, 7],
    [7, 1, 7, 1, 7],
    [5, 5, 7, 1, 1],
    [7, 4, 7, 1, 7],
    [7, 4, 7, 5, 7],
    [7, 1, 1, 2, 2],
    [7, 5, 7, 5, 7],
    [7, 5, 7, 1, 7],
];

fn render(tile: &TileKey) -> Vec<u8> {
    let label = (tile.page + 1).to_string();
    let scale = tile.scale();
    let mut rgba = Vec::with_capacity(tile.width as usize * tile.height as usize * 4);
    for y in 0..tile.height {
        for x in 0..tile.width {
            let point = (f64::from(tile.x + x) / scale, f64::from(tile.y + y) / scale);
            let color = if in_label(&label, point) {
                [30, 30, 30, 255]
            } else if x == 0 || y == 0 {
                [120, 160, 230, 255]
            } else {
                [255, 255, 255, 255]
            };
            rgba.extend_from_slice(&color);
        }
    }
    rgba
}

/// The page number starts 72 points from the top left corner, in 20 point cells.
fn in_label(label: &str, (x, y): (f64, f64)) -> bool {
    let (column, row) = ((x - 72.0) / 20.0, (y - 72.0) / 20.0);
    if column < 0.0 || !(0.0..5.0).contains(&row) {
        return false;
    }
    let column = column as usize;
    let Some(digit) = label.as_bytes().get(column / 4) else {
        return false;
    };
    column % 4 < 3 && DIGITS[usize::from(digit - b'0')][row as usize] >> (2 - column % 4) & 1 == 1
}

#[cfg(test)]
mod tests {
    use super::*;
    use reader_core::{DocumentId, RequestId, Revision};

    fn tile(page: u32) -> TileKey {
        TileKey {
            document: DocumentId(1),
            revision: Revision(1),
            page,
            scale_milli: 1000,
            x: 0,
            y: 0,
            width: 512,
            height: 280,
        }
    }

    #[test]
    fn pages_are_deterministic_and_show_their_number() {
        assert_eq!(render(&tile(0)), render(&tile(0)));
        assert_ne!(render(&tile(0)), render(&tile(1)));
        assert_eq!(render(&tile(0)).len(), 512 * 280 * 4);
    }

    #[test]
    fn every_request_gets_an_answer() {
        let backend = start_fake();
        for request in 0..20 {
            let request = RequestId(request);
            let tile = tile(0);
            backend
                .sender
                .send(ToWorker::Render { request, tile })
                .unwrap();
            backend.sender.send(ToWorker::Cancel { request }).unwrap();
        }
        drop(backend.sender);
        let mut answered = std::collections::BTreeSet::new();
        for answer in backend.receiver {
            match answer {
                FromWorker::Rendered { request, .. } | FromWorker::Dropped { request } => {
                    answered.insert(request);
                }
                other => panic!("{other:?}"),
            }
        }
        assert_eq!(answered.len(), 20);
    }
}
