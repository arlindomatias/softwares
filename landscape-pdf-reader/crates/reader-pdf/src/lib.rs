//! PDF worker. The thread that calls `run` makes every PDFium call.

mod background;
mod documents;
mod geometry;
mod text;

use std::collections::VecDeque;
use std::error::Error;
use std::io::{Read, Write};
use std::ops::ControlFlow;
use std::path::Path;
use std::sync::mpsc::{self, TryRecvError};
use std::thread;

use pdfium_render::prelude::Pdfium;
use reader_core::protocol::{FromWorker, ToWorker, read_message, write_message};

use reader_core::DocumentId;

use background::{Job, Search, Task};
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

    let mut queue = Queue::default();
    let mut working = None;
    loop {
        if queue.ready.is_empty() && queue.background.is_empty() {
            match receiver.recv() {
                Ok(message) => queue.add(message?),
                Err(_) => return Ok(()),
            }
        }
        loop {
            match receiver.try_recv() {
                Ok(message) => queue.add(message?),
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => return Ok(()),
            }
        }
        if let Some(document) = queue.next_document()
            && working.replace(document) != Some(document)
        {
            write_message(&mut output, &FromWorker::Working { document })?;
        }
        let reply = match queue.ready.pop_front() {
            Some(ToWorker::Open {
                document,
                revision,
                path,
                password,
            }) => match documents.open(document, revision, &path, password.as_ref()) {
                Ok((file, pages)) => FromWorker::Opened {
                    document,
                    revision,
                    file,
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
            // `Queue::add` turns the other messages into jobs or removes them.
            Some(_) => continue,
            None => {
                let Some(mut job) = queue.background.pop_front() else {
                    continue;
                };
                match job.step(&mut documents) {
                    ControlFlow::Break(reply) => reply,
                    ControlFlow::Continue(reply) => {
                        // Jobs take turns, so a long search does not delay links.
                        queue.background.push_back(job);
                        let Some(reply) = reply else { continue };
                        reply
                    }
                }
            }
        };
        write_message(&mut output, &reply)?;
    }
}

#[derive(Default)]
struct Queue {
    /// `Open`, `Close`, `Render` and `Cancel`, in order.
    ready: VecDeque<ToWorker>,
    /// Runs one step at a time while `ready` is empty.
    background: VecDeque<Job>,
}

impl Queue {
    /// The document that the next step reads.
    fn next_document(&self) -> Option<DocumentId> {
        match self.ready.front() {
            Some(ToWorker::Open { document, .. }) => Some(*document),
            Some(ToWorker::Render { tile, .. }) => Some(tile.document),
            Some(_) => None,
            None => Some(self.background.front()?.document),
        }
    }

    fn add(&mut self, message: ToWorker) {
        let (document, revision, task) = match message {
            ToWorker::Cancel { request: cancelled } => {
                // The cancel replaces the queued render and moves to the front.
                // Without one it is ignored, since that request has its answer.
                let queued = self.ready.iter().position(
                    |m| matches!(m, ToWorker::Render { request, .. } if *request == cancelled),
                );
                if let Some(index) = queued {
                    self.ready.remove(index);
                    self.ready.push_front(message);
                }
                return;
            }
            ToWorker::StopSearch { request } => {
                self.background
                    .retain(|job| !matches!(&job.task, Task::Search(s) if s.request == request));
                return;
            }
            ToWorker::Outline { document, revision } => {
                (document, revision, Task::Outline(Vec::new(), false))
            }
            ToWorker::Properties { document, revision } => (document, revision, Task::Properties),
            ToWorker::Links {
                document,
                revision,
                page,
            } => (document, revision, Task::Links(page, None, 0)),
            ToWorker::Text {
                document,
                revision,
                page,
            } => (document, revision, Task::Text(page)),
            ToWorker::Search {
                request,
                document,
                revision,
                query,
                first_page,
            } => {
                self.background
                    .retain(|job| !matches!(job.task, Task::Search(_)));
                let search = Search::new(request, &query, first_page);
                (document, revision, Task::Search(search))
            }
            _ => {
                self.ready.push_back(message);
                return;
            }
        };
        self.background.push_back(Job {
            document,
            revision,
            task,
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use reader_core::protocol::TileKey;
    use reader_core::{Colors, RequestId, Revision, Rotation};

    fn render(request: u64) -> ToWorker {
        ToWorker::Render {
            request: RequestId(request),
            tile: TileKey {
                document: DocumentId(1),
                revision: Revision(1),
                page: 0,
                rotation: Rotation::default(),
                colors: Colors::Original,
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
        let mut queue = Queue::default();
        for message in [render(1), render(2), render(3), cancel(2), cancel(2)] {
            queue.add(message);
        }
        assert_eq!(queue.ready, [cancel(2), render(1), render(3)]);
    }

    #[test]
    fn cancel_of_an_answered_render_is_ignored() {
        let mut queue = Queue::default();
        queue.add(cancel(1));
        assert!(queue.ready.is_empty());
    }
}
