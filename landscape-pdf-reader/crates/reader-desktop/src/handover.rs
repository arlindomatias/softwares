//! Gives a file to the reader that already runs. Both use the same data folder.

use std::io;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::mpsc::channel;
use std::thread;
use std::time::{Duration, Instant};

use eframe::egui::Context;
use interprocess::local_socket::{
    GenericFilePath, Listener, ListenerOptions, Name, Stream, prelude::*,
};
use reader_core::protocol::{read_message, write_message};
use reader_store::SessionFile;
use serde::{Deserialize, Serialize};

use crate::state::Shared;

/// The other reader may be starting or closing.
const PATIENCE: Duration = Duration::from_secs(5);
const RETRY: Duration = Duration::from_millis(100);

#[derive(Debug, PartialEq, Serialize, Deserialize)]
struct Request {
    path: PathBuf,
    /// Lets the other reader come forward on Wayland.
    token: Option<String>,
}

/// What the first reader owns.
pub struct First {
    pub session: SessionFile,
    /// `None` if the system refused it. Files then open in a second reader.
    pub listener: Option<Listener>,
}

pub enum Start {
    First(First),
    /// Runs beside the first reader, or without a place for its files.
    Second,
    /// The first reader opens the file.
    Done,
}

/// Becomes the first reader, or gives it `file`.
pub fn start(session: &Path, file: Option<&Path>) -> Start {
    let request = file.map(|file| Request {
        path: std::path::absolute(file).unwrap_or_else(|_| file.into()),
        token: std::env::var("XDG_ACTIVATION_TOKEN").ok(),
    });
    let request = request.map(Arc::new);
    let end = Instant::now() + PATIENCE;
    loop {
        match SessionFile::claim(session.into()) {
            Ok(Some(claimed)) => {
                return Start::First(First {
                    session: claimed,
                    listener: listen(session).ok(),
                });
            }
            Ok(None) => {}
            Err(_) => return Start::Second,
        }
        let Some(request) = &request else {
            return Start::Second;
        };
        if send(session, request, end) {
            return Start::Done;
        }
        if Instant::now() > end {
            return Start::Second;
        }
        thread::sleep(RETRY);
    }
}

#[cfg(unix)]
fn name(session: &Path) -> io::Result<Name<'static>> {
    session
        .with_extension("sock")
        .to_fs_name::<GenericFilePath>()
}

/// Pipes have no folder on Windows, so the name stands for it.
#[cfg(windows)]
fn name(session: &Path) -> io::Result<Name<'static>> {
    use std::hash::{DefaultHasher, Hash, Hasher};
    let mut hasher = DefaultHasher::new();
    session.hash(&mut hasher);
    let name = format!(r"\\.\pipe\landscape-pdf-reader-{:016x}", hasher.finish());
    name.to_fs_name::<GenericFilePath>()
}

/// Only for the owner of the session.
fn listen(session: &Path) -> io::Result<Listener> {
    // A reader that crashed leaves its socket behind.
    #[cfg(unix)]
    let _ = std::fs::remove_file(session.with_extension("sock"));
    ListenerOptions::new().name(name(session)?).create_sync()
}

/// Whether the other reader took the request before `end`.
fn send(session: &Path, request: &Arc<Request>, end: Instant) -> bool {
    let Ok(name) = name(session) else {
        return false;
    };
    let (answer, taken) = channel();
    let request = Arc::clone(request);
    // A reader that hangs must not hold this one.
    thread::spawn(move || {
        let ask = || -> io::Result<bool> {
            let mut stream = Stream::connect(name)?;
            write_message(&mut stream, &*request)?;
            Ok(read_message::<bool>(&mut stream)?.unwrap_or(false))
        };
        let _ = answer.send(ask().unwrap_or(false));
    });
    let left = end.saturating_duration_since(Instant::now());
    taken.recv_timeout(left).unwrap_or(false)
}

/// Opens what other readers send, until the program ends.
pub fn serve(listener: Listener, shared: &Arc<Shared>, ctx: &Context) {
    let (shared, ctx) = (Arc::clone(shared), ctx.clone());
    thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut stream) = stream else {
                // For example too many open files.
                thread::sleep(RETRY);
                continue;
            };
            let (shared, ctx) = (Arc::clone(&shared), ctx.clone());
            thread::spawn(move || {
                let Ok(Some(request)) = read_message::<Request>(&mut stream) else {
                    return;
                };
                // The other one waits for the end and then starts by itself.
                if shared.lock().quitting {
                    return;
                }
                if write_message(&mut stream, &true).is_ok() {
                    shared.open_from_outside(&ctx, &request.path, request.token);
                }
            });
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_first_reader_gets_the_file() {
        let folder = std::env::temp_dir().join(format!("handover-{}", std::process::id()));
        let session = folder.join("session.json");
        let Start::First(first) = start(&session, None) else {
            panic!("nobody else runs");
        };
        assert!(matches!(start(&session, None), Start::Second));

        let listener = first.listener.unwrap();
        let other = thread::spawn({
            let session = session.clone();
            move || matches!(start(&session, Some(Path::new("a b.pdf"))), Start::Done)
        });
        // A reader that is closing does not answer. The next attempt is taken.
        for taken in [false, true] {
            let mut stream = listener.accept().unwrap();
            let request: Request = read_message(&mut stream).unwrap().unwrap();
            assert_eq!(request.path, std::path::absolute("a b.pdf").unwrap());
            if taken {
                write_message(&mut stream, &true).unwrap();
            }
        }
        assert!(other.join().unwrap());

        // The next one waits until the first is gone and takes its place.
        drop(listener);
        let next = thread::spawn({
            let session = session.clone();
            move || matches!(start(&session, Some(Path::new("a.pdf"))), Start::First(_))
        });
        thread::sleep(3 * RETRY);
        drop(first.session);
        assert!(next.join().unwrap());
        std::fs::remove_dir_all(folder).unwrap();
    }
}
