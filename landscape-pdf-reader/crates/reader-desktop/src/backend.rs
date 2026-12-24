//! The channel pair between the interface and the PDF worker.
//! `start_worker` runs the PDFium process. `start_fake` serves generated pages.

use std::env::consts::EXE_SUFFIX;
use std::io::{self, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread;

use reader_core::protocol::{FromWorker, ToWorker, read_message, write_message};

pub type Channels = (Sender<ToWorker>, Receiver<FromWorker>);
/// Starts another worker after the last one ended. It knows no document.
pub type Restart = Box<dyn Fn() -> io::Result<Channels> + Send>;

pub struct Backend {
    pub sender: Sender<ToWorker>,
    pub receiver: Receiver<FromWorker>,
    pub restart: Restart,
}

impl Backend {
    fn new(restart: Restart) -> io::Result<Self> {
        let (sender, receiver) = restart()?;
        Ok(Self {
            sender,
            receiver,
            restart,
        })
    }
}

/// Starts the PDF worker process found in `folder`. Closing the sender ends it.
/// The receiver closes when the worker stops.
pub fn start_worker(folder: &Path) -> io::Result<Backend> {
    let folder = folder.to_owned();
    Backend::new(Box::new(move || spawn(&folder)))
}

fn spawn(folder: &Path) -> io::Result<Channels> {
    let worker = folder.join(format!("reader-pdf-worker{EXE_SUFFIX}"));
    if !worker.is_file() {
        return Err(io::Error::other(format!(
            "{} is missing. Run cargo build --workspace.",
            worker.display()
        )));
    }
    let library = find_library(folder)
        .ok_or_else(|| io::Error::other("PDFium is missing. Run scripts/fetch-pdfium.sh."))?;
    let mut command = Command::new(worker);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = command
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
    Ok((sender, receiver))
}

/// Beside the worker, or in the source tree that holds `target/<profile>`.
fn find_library(folder: &Path) -> Option<PathBuf> {
    let (name, source) = if cfg!(windows) {
        ("pdfium.dll", "vendor/pdfium/bin")
    } else {
        ("libpdfium.so", "vendor/pdfium/lib")
    };
    let beside = folder.join(name);
    let vendored = folder
        .parent()
        .filter(|target| target.ends_with("target"))
        .map(|target| target.with_file_name(source).join(name));
    std::iter::once(beside)
        .chain(vendored)
        .find(|path| path.is_file())
}

/// Serves generated pages without PDFium. See `fake.rs` for the documents.
pub fn start_fake() -> Backend {
    let start = || {
        let (sender, requests) = channel();
        let (answers, receiver) = channel();
        thread::spawn(move || crate::fake::serve(&requests, &answers));
        Ok((sender, receiver))
    };
    Backend::new(Box::new(start)).expect("a thread always starts")
}
