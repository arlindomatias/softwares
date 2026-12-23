//! PDF worker. The thread that calls `run` makes every PDFium call.

mod documents;

use std::collections::VecDeque;
use std::error::Error;
use std::io::{Read, Write};
use std::path::Path;
use std::sync::mpsc::{self, TryRecvError};
use std::thread;

use pdfium_render::prelude::Pdfium;
use reader_core::protocol::{FromWorker, ToWorker, read_message, write_message};

use documents::Documents;

/// Serves requests until `input` ends. Work still queued at that point is
/// discarded. An undecodable message is fatal, because it names no request
/// that could be answered.
pub fn run(
    library: &Path,
    mut input: impl Read + Send + 'static,
    mut output: impl Write,
) -> Result<(), Box<dyn Error>> {
    let pdfium = Pdfium::new(Pdfium::bind_to_library(library)?);
    let mut documents = Documents::new(&pdfium);

    let (sender, receiver) = mpsc::channel();
    thread::spawn(move || {
        while let Some(message) = read_message::<ToWorker>(&mut input).transpose() {
            let failed = message.is_err();
            if sender.send(message).is_err() || failed {
                break;
            }
        }
    });

    let mut queue = VecDeque::new();
    loop {
        if queue.is_empty() {
            match receiver.recv() {
                Ok(message) => enqueue(&mut queue, message?),
                Err(_) => return Ok(()),
            }
        }
        loop {
            match receiver.try_recv() {
                Ok(message) => enqueue(&mut queue, message?),
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => return Ok(()),
            }
        }
        let reply = match queue.pop_front() {
            Some(ToWorker::Open {
                document,
                revision,
                path,
            }) => match documents.open(document, revision, &path) {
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
            Some(ToWorker::Render { request, tile }) => match documents.render(&tile) {
                Ok(rgba) => FromWorker::Rendered {
                    request,
                    tile,
                    rgba,
                },
                Err(message) => FromWorker::RenderFailed {
                    request,
                    tile,
                    message,
                },
            },
            Some(ToWorker::Cancel { request }) => FromWorker::Dropped { request },
            Some(ToWorker::Close { document }) => {
                documents.close(document);
                continue;
            }
            None => continue,
        };
        write_message(&mut output, &reply)?;
    }
}

/// A `Cancel` replaces the queued render it names and moves to the front.
/// Without a queued render it is ignored, since that request has its answer.
fn enqueue(queue: &mut VecDeque<ToWorker>, message: ToWorker) {
    let ToWorker::Cancel { request: cancelled } = message else {
        queue.push_back(message);
        return;
    };
    let queued = queue
        .iter()
        .position(|m| matches!(m, ToWorker::Render { request, .. } if *request == cancelled));
    if let Some(index) = queued {
        queue.remove(index);
        queue.push_front(message);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use reader_core::protocol::TileKey;
    use reader_core::{DocumentId, RequestId, Revision};

    fn render(request: u64) -> ToWorker {
        ToWorker::Render {
            request: RequestId(request),
            tile: TileKey {
                document: DocumentId(1),
                revision: Revision(1),
                page: 0,
                scale_milli: 1000,
                x: 0,
                y: 0,
                width: 1,
                height: 1,
            },
        }
    }

    fn cancel(request: u64) -> ToWorker {
        ToWorker::Cancel {
            request: RequestId(request),
        }
    }

    #[test]
    fn cancel_replaces_only_its_queued_render() {
        let mut queue = VecDeque::new();
        for message in [render(1), render(2), render(3), cancel(2), cancel(2)] {
            enqueue(&mut queue, message);
        }
        assert_eq!(queue, [cancel(2), render(1), render(3)]);
    }

    #[test]
    fn cancel_of_an_answered_render_is_ignored() {
        let mut queue = VecDeque::new();
        enqueue(&mut queue, cancel(1));
        assert!(queue.is_empty());
    }
}
