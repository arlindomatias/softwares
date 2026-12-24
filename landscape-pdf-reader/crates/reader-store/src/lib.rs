//! Keeps annotations in a local SQLite database, and the session in a small file.

mod database;
mod fingerprint;
mod private;
mod session;
#[cfg(test)]
mod tests;
mod worker;

use std::path::PathBuf;
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread::{self, JoinHandle};

use reader_core::annotations::{FromStore, ToStore};

pub use session::SessionFile;
use worker::{Event, Worker};

pub struct Store {
    pub sender: Sender<ToStore>,
    pub receiver: Receiver<FromStore>,
    /// Ends after the sender is dropped and everything sent was tried.
    pub thread: JoinHandle<()>,
}

/// Starts the store thread. The thread opens or creates `database`, and errors
/// arrive as `LoadFailed` and `SaveFailed`, so reading works without a store.
///
/// A load is not answered if its document is closed or loaded again before it
/// ends. A save that waits for a load is answered when that load ends, and one
/// answer can cover several saves.
pub fn start(database: PathBuf) -> Store {
    let (sender, requests) = channel();
    let (answers, receiver) = channel();
    let (events, incoming) = channel();
    let mut worker = Worker::new(database, events.clone(), answers);
    thread::spawn(move || {
        for request in requests {
            if events.send(Event::Request(request)).is_err() {
                return;
            }
        }
        let _ = events.send(Event::End);
    });
    let thread = thread::spawn(move || {
        for event in incoming {
            worker.handle(event);
            if worker.is_done() {
                return;
            }
        }
    });
    Store {
        sender,
        receiver,
        thread,
    }
}
