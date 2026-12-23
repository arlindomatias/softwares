//! Keeps annotations in a local SQLite database.

use std::path::PathBuf;
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread::{self, JoinHandle};

use reader_core::annotations::{FromStore, ToStore};

pub struct Store {
    pub sender: Sender<ToStore>,
    pub receiver: Receiver<FromStore>,
    /// Ends after the sender is dropped and everything sent was tried.
    pub thread: JoinHandle<()>,
}

/// Starts the store thread. The thread opens or creates `database`, and errors
/// arrive as `LoadFailed` and `SaveFailed`, so reading works without a store.
pub fn start(database: PathBuf) -> Store {
    let (sender, requests) = channel();
    let (answers, receiver) = channel();
    let thread = thread::spawn(move || {
        // Filled in by M3.2.
        let _ = &database;
        for request in requests {
            if let ToStore::Load {
                document, revision, ..
            } = request
            {
                let _ = answers.send(FromStore::LoadFailed {
                    document,
                    revision,
                    message: "the store is not implemented".into(),
                });
            }
        }
    });
    Store {
        sender,
        receiver,
        thread,
    }
}
