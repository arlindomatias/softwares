//! A worker with generated documents, for tests and live checks.
//!
//! A document has twelve pages with text, an outline, labels and links. Page 4
//! is landscape and page 11 has no text. A file name with "plain" has no
//! outline, labels or text. One with "long" has 600 pages.
//!
//! A file name with "protected" needs the password "secret".
//!
//! A file name with "crash" and a search for "crash" end the worker.

use std::collections::{HashMap, VecDeque};
use std::path::Path;
use std::sync::mpsc::{Receiver, Sender};

use reader_core::protocol::{
    FileId, FromWorker, Glyph, Link, LinkTarget, MAX_MATCHES, Match, OpenError, OutlineItem,
    Password, Properties, TileKey, ToWorker,
};
use reader_core::{Colors, Destination, DocumentId, PageRect, PageSize, RequestId, Revision};

const PORTRAIT: PageSize = PageSize {
    width: 612.0,
    height: 792.0,
};
const LANDSCAPE: PageSize = PageSize {
    width: 792.0,
    height: 612.0,
};
const LANDSCAPE_PAGE: u32 = 3;
const SCANNED_PAGE: u32 = 10;

const TEXT: [&str; 6] = [
    "The samples were collected at three sites during the same season.",
    "Figure 4 shows the change in concentration over time.",
    "All methods follow the protocol of the earlier study.",
    "Each site was visited twice, once in the dry season.",
    "The results agree with the model in most of the samples.",
    "See the Appendix for the full list of sites.",
];
/// Link text in `TEXT` and the page it leads to.
const LINKS: [(&str, u32); 2] = [("Figure 4", 7), ("Appendix", 9)];
/// Link text in `TEXT` and its address.
pub const WEB_LINK: (&str, &str) = ("earlier study", "https://example.org/study?a=1&b=2");
const LINES: u32 = 24;
const LEFT: f32 = 72.0;
const FIRST_LINE: f32 = 200.0;
const LINE_HEIGHT: f32 = 16.0;
const LETTER: (f32, f32) = (6.0, 9.0);

#[derive(Clone, Copy)]
struct Fake {
    pages: u32,
    plain: bool,
}

struct Search {
    request: RequestId,
    document: DocumentId,
    query: String,
    first_page: u32,
    done: u32,
    matches: usize,
    pages_without_text: u32,
}

#[derive(Default)]
struct Worker {
    documents: HashMap<(DocumentId, Revision), Fake>,
    renders: VecDeque<ToWorker>,
    background: VecDeque<ToWorker>,
    search: Option<Search>,
}

pub fn serve(requests: &Receiver<ToWorker>, answers: &Sender<FromWorker>) {
    let mut worker = Worker::default();
    loop {
        let idle =
            worker.renders.is_empty() && worker.background.is_empty() && worker.search.is_none();
        let first = if idle { requests.recv().ok() } else { None };
        if idle && first.is_none() {
            return;
        }
        let mut received = Vec::new();
        for message in first.into_iter().chain(requests.try_iter()) {
            if let Some(document) = crashes(&message) {
                let _ = answers.send(FromWorker::Working { document });
                return;
            }
            received.extend(worker.receive(message));
        }
        let answer = worker.work();
        for answer in received.into_iter().chain(answer) {
            if answers.send(answer).is_err() {
                return;
            }
        }
    }
}

/// The document whose work ends the worker.
fn crashes(message: &ToWorker) -> Option<DocumentId> {
    match message {
        ToWorker::Open { document, path, .. } if path.to_string_lossy().contains("crash") => {
            Some(*document)
        }
        ToWorker::Search {
            document, query, ..
        } if query == "crash" => Some(*document),
        _ => None,
    }
}

impl Worker {
    fn receive(&mut self, message: ToWorker) -> Option<FromWorker> {
        match message {
            ToWorker::Render { .. } => self.renders.push_back(message),
            ToWorker::Outline { .. }
            | ToWorker::Properties { .. }
            | ToWorker::Links { .. }
            | ToWorker::Text { .. } => {
                self.background.push_back(message);
            }
            ToWorker::Open {
                document,
                revision,
                path,
                password,
            } => {
                return Some(match open(&path, password.as_ref()) {
                    Ok(fake) => {
                        self.documents.insert((document, revision), fake);
                        FromWorker::Opened {
                            document,
                            revision,
                            file: FileId::default(),
                            pages: (0..fake.pages).map(page_size).collect(),
                        }
                    }
                    Err(error) => FromWorker::OpenFailed {
                        document,
                        revision,
                        error,
                    },
                });
            }
            ToWorker::Close { document } => {
                self.documents.retain(|(id, _), _| *id != document);
                self.search.take_if(|search| search.document == document);
            }
            ToWorker::Cancel { request } => {
                self.renders.retain(
                    |queued| !matches!(queued, ToWorker::Render { request: r, .. } if *r == request),
                );
                return Some(FromWorker::Dropped { request });
            }
            ToWorker::Search {
                request,
                document,
                query,
                first_page,
                ..
            } => {
                self.search = Some(Search {
                    request,
                    document,
                    query: query.to_lowercase(),
                    first_page,
                    done: 0,
                    matches: 0,
                    pages_without_text: 0,
                });
            }
            ToWorker::StopSearch { request } => {
                self.search.take_if(|search| search.request == request);
            }
        }
        None
    }

    /// One render, or else one piece of background work.
    fn work(&mut self) -> Option<FromWorker> {
        if let Some(ToWorker::Render { request, tile }) = self.renders.pop_front() {
            let plain = self.fake(tile.document, tile.revision).plain;
            let rgba = render(&tile, plain);
            return Some(FromWorker::Rendered {
                request,
                tile,
                rgba,
            });
        }
        match self.background.pop_front() {
            Some(ToWorker::Outline { document, revision }) => {
                let fake = self.fake(document, revision);
                let (items, labels) = if fake.plain {
                    (Vec::new(), Vec::new())
                } else {
                    (outline(), (0..fake.pages).map(label).collect())
                };
                Some(FromWorker::Outline {
                    document,
                    revision,
                    items,
                    labels,
                })
            }
            Some(ToWorker::Properties { document, revision }) => Some(FromWorker::Properties {
                document,
                revision,
                properties: properties(self.fake(document, revision).plain),
            }),
            Some(ToWorker::Links {
                document,
                revision,
                page,
            }) => Some(FromWorker::Links {
                document,
                revision,
                page,
                links: links(page, self.fake(document, revision).plain),
            }),
            Some(ToWorker::Text {
                document,
                revision,
                page,
            }) => Some(FromWorker::Text {
                document,
                revision,
                page,
                glyphs: glyphs(page, self.fake(document, revision).plain),
            }),
            _ => self.search_page(),
        }
    }

    fn fake(&self, document: DocumentId, revision: Revision) -> Fake {
        let empty = Fake {
            pages: 0,
            plain: true,
        };
        let fake = self.documents.get(&(document, revision));
        fake.copied().unwrap_or(empty)
    }

    fn search_page(&mut self) -> Option<FromWorker> {
        let search = self.search.as_mut()?;
        let mut documents = self.documents.iter();
        let opened = documents.find(|((document, _), _)| *document == search.document);
        let Some((_, fake)) = opened else {
            self.search = None;
            return None;
        };
        let limited = search.matches >= MAX_MATCHES;
        if search.done == fake.pages || limited {
            let answer = FromWorker::SearchDone {
                request: search.request,
                pages_without_text: search.pages_without_text,
                limited,
            };
            self.search = None;
            return Some(answer);
        }
        let page = (search.first_page + search.done) % fake.pages;
        search.done += 1;
        let lines = lines(page, fake.plain);
        search.pages_without_text += u32::from(lines.is_empty());
        let mut matches: Vec<_> = (lines.iter().enumerate())
            .flat_map(|(line, text)| find(line, text, &search.query))
            .collect();
        matches.truncate(MAX_MATCHES - search.matches);
        search.matches += matches.len();
        (!matches.is_empty()).then_some(FromWorker::Found {
            request: search.request,
            page,
            matches,
        })
    }
}

fn open(path: &Path, password: Option<&Password>) -> Result<Fake, OpenError> {
    if path.extension().is_none_or(|e| e != "pdf") {
        return Err(OpenError::Malformed("not a .pdf file".into()));
    }
    let name = path.file_stem().unwrap_or_default().to_string_lossy();
    if name.contains("protected") {
        match password {
            None => return Err(OpenError::PasswordRequired),
            Some(password) if password.0 != "secret" => return Err(OpenError::WrongPassword),
            Some(_) => {}
        }
    }
    Ok(Fake {
        pages: if name.contains("long") { 600 } else { 12 },
        plain: name.contains("plain"),
    })
}

fn page_size(page: u32) -> PageSize {
    if page == LANDSCAPE_PAGE {
        LANDSCAPE
    } else {
        PORTRAIT
    }
}

/// "i", "ii", then "1" on the third page.
fn label(page: u32) -> String {
    match page {
        0 => "i".into(),
        1 => "ii".into(),
        page => (page - 1).to_string(),
    }
}

fn outline() -> Vec<OutlineItem> {
    let line = |title: &str, depth, page: Option<u32>, top| OutlineItem {
        title: title.into(),
        depth,
        destination: page.map(|page| Destination { page, top }),
    };
    vec![
        line("Introduction", 0, Some(2), None),
        line("Methods", 0, Some(4), None),
        line(
            "Collection of the samples at the three sites",
            1,
            Some(4),
            Some(300.0),
        ),
        line("Dry season", 2, Some(5), None),
        line("Wet season", 2, Some(5), Some(400.0)),
        line("Results", 0, Some(6), None),
        line("Figures", 0, None, None),
        line("Figure 4", 1, Some(7), None),
        line("Appendix", 0, Some(9), None),
    ]
}

fn lines(page: u32, plain: bool) -> Vec<&'static str> {
    if plain || page == SCANNED_PAGE {
        return Vec::new();
    }
    let line = |line| TEXT[(page + line) as usize % TEXT.len()];
    (0..LINES).map(line).collect()
}

fn letters(line: usize, start: usize, count: usize) -> PageRect {
    let left = LEFT + start as f32 * LETTER.0;
    let top = FIRST_LINE + line as f32 * LINE_HEIGHT;
    PageRect {
        left,
        top,
        right: left + count as f32 * LETTER.0,
        bottom: top + LETTER.1,
    }
}

fn find(line: usize, text: &str, query: &str) -> Vec<Match> {
    let lower = text.to_lowercase();
    let found = |(start, found): (usize, &str)| {
        let end = start + found.len();
        Match {
            rects: vec![letters(line, start, found.len())],
            before: text[..start].into(),
            text: text[start..end].into(),
            after: text[end..].into(),
        }
    };
    lower.match_indices(query).map(found).collect()
}

fn glyphs(page: u32, plain: bool) -> Vec<Glyph> {
    let mut glyphs = Vec::new();
    for (line, text) in lines(page, plain).iter().enumerate() {
        // Like PDFium, a line ends with white space.
        glyphs.extend(
            text.chars()
                .chain([' '])
                .enumerate()
                .map(|(i, char)| Glyph {
                    char,
                    line: line as u32,
                    rect: (char != ' ').then(|| letters(line, i, 1)),
                }),
        );
    }
    glyphs
}

fn properties(plain: bool) -> Properties {
    if plain {
        return Properties::default();
    }
    Properties {
        title: "River water".into(),
        author: "Ana Lima".into(),
        created: "D:20240115103000-03'00'".into(),
        version: "1.7".into(),
        file_size: 1_234_567,
        file_modified: Some(1_700_000_000),
        ..Properties::default()
    }
}

fn links(page: u32, plain: bool) -> Vec<Link> {
    let mut links = Vec::new();
    for (line, text) in lines(page, plain).iter().enumerate() {
        let pages = LINKS.map(|(words, page)| {
            let destination = Destination { page, top: None };
            (words, LinkTarget::Page(destination))
        });
        let web = (WEB_LINK.0, LinkTarget::Web(WEB_LINK.1.into()));
        for (words, target) in pages.into_iter().chain([web]) {
            links.extend(text.find(words).map(|start| Link {
                rect: letters(line, start, words.len()),
                target,
                text: words.into(),
            }));
        }
    }
    links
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

/// The page number from 72 points off the top left corner, and one bar per word.
fn shapes(page: u32, plain: bool) -> Vec<(PageRect, [u8; 3])> {
    let mut shapes = Vec::new();
    let number = (page + 1).to_string();
    for (index, digit) in number.bytes().enumerate() {
        for (row, bits) in DIGITS[usize::from(digit - b'0')].iter().enumerate() {
            for column in (0..3).filter(|column| bits >> (2 - column) & 1 == 1) {
                let left = 72.0 + 20.0 * (index * 4 + column) as f32;
                let top = 72.0 + 20.0 * row as f32;
                let cell = PageRect {
                    left,
                    top,
                    right: left + 20.0,
                    bottom: top + 20.0,
                };
                shapes.push((cell, [30, 30, 30]));
            }
        }
    }
    for (line, text) in lines(page, plain).iter().enumerate() {
        let mut start = 0;
        for word in text.split(' ') {
            shapes.push((letters(line, start, word.len()), [90, 90, 90]));
            start += word.len() + 1;
        }
    }
    let links = links(page, plain).into_iter();
    shapes.extend(links.map(|link| (link.rect, [30, 90, 200])));
    shapes
}

fn render(tile: &TileKey, plain: bool) -> Vec<u8> {
    let (width, height) = (tile.width as usize, tile.height as usize);
    let color = |rgb: [u8; 3]| {
        let [r, g, b] = match tile.colors {
            Colors::Original => rgb,
            Colors::Night => night(rgb),
        };
        [r, g, b, 255]
    };
    let mut rgba = color([255, 255, 255]).repeat(width * height);
    let mut fill = |x: std::ops::Range<usize>, y: std::ops::Range<usize>, rgb| {
        for row in y {
            for pixel in rgba[(row * width + x.start) * 4..(row * width + x.end) * 4].chunks_mut(4)
            {
                pixel.copy_from_slice(&color(rgb));
            }
        }
    };
    let pixels = |start: f32, end: f32, offset: u32, limit: usize| {
        let pixel = |points: f32| f64::from(points) * tile.scale() - f64::from(offset);
        let limit = |value: f64| value.round().clamp(0.0, limit as f64) as usize;
        limit(pixel(start))..limit(pixel(end))
    };
    for (rect, rgb) in shapes(tile.page, plain) {
        let rect = tile.rotation.rect(rect, page_size(tile.page));
        fill(
            pixels(rect.left, rect.right, tile.x, width),
            pixels(rect.top, rect.bottom, tile.y, height),
            rgb,
        );
    }
    rgba
}

/// Turns light into dark and keeps the hue.
fn night(rgb: [u8; 3]) -> [u8; 3] {
    let [r, g, b] = rgb.map(i32::from);
    let sum = r.max(g).max(b) + r.min(g).min(b);
    [r, g, b].map(|channel| (30 + (channel + 255 - sum) * 200 / 255) as u8)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::backend::{Backend, start_fake};
    use reader_core::Rotation;

    fn tile(page: u32) -> TileKey {
        TileKey {
            document: DocumentId(1),
            revision: Revision(1),
            page,
            rotation: Rotation::default(),
            colors: Colors::Original,
            scale_milli: 1000,
            x: 0,
            y: 0,
            width: 512,
            height: 280,
        }
    }

    fn opened(path: &str) -> Backend {
        let backend = start_fake();
        let open = ToWorker::Open {
            document: DocumentId(1),
            revision: Revision(1),
            path: path.into(),
            password: None,
        };
        backend.sender.send(open).unwrap();
        let answer = backend.receiver.recv().unwrap();
        assert!(matches!(answer, FromWorker::Opened { .. }));
        backend
    }

    fn search(path: &str, query: &str) -> (Vec<u32>, usize, u32, bool) {
        let backend = opened(path);
        let search = ToWorker::Search {
            request: RequestId(1),
            document: DocumentId(1),
            revision: Revision(1),
            query: query.into(),
            first_page: 5,
        };
        backend.sender.send(search).unwrap();
        let (mut pages, mut count) = (Vec::new(), 0);
        for answer in &backend.receiver {
            match answer {
                FromWorker::Found { page, matches, .. } => {
                    pages.push(page);
                    count += matches.len();
                }
                FromWorker::SearchDone {
                    pages_without_text,
                    limited,
                    ..
                } => return (pages, count, pages_without_text, limited),
                other => panic!("{other:?}"),
            }
        }
        panic!("the worker stopped");
    }

    #[test]
    fn pages_are_deterministic_and_show_their_number() {
        assert_eq!(render(&tile(0), true), render(&tile(0), true));
        assert_ne!(render(&tile(0), true), render(&tile(1), true));
        assert_eq!(render(&tile(0), true).len(), 512 * 280 * 4);
    }

    #[test]
    fn rotation_and_night_change_the_picture() {
        let turned = TileKey {
            rotation: Rotation::new(1),
            ..tile(0)
        };
        let night = TileKey {
            colors: Colors::Night,
            ..tile(0)
        };
        let normal = render(&tile(0), false);
        assert_ne!(render(&turned, false), normal);
        assert_eq!(normal[..3], [255, 255, 255]);
        assert_eq!(render(&night, false)[..3], [30, 30, 30]);
    }

    #[test]
    fn a_search_starts_at_its_first_page_and_reports_its_limits() {
        let (pages, count, without_text, limited) = search("/a.pdf", "figure 4");
        assert_eq!((pages[0], *pages.last().unwrap()), (5, 4));
        assert_eq!((pages.len(), count), (11, 44));
        assert_eq!((without_text, limited), (1, false));
        assert_eq!(search("/a.pdf", "nothing").1, 0);
        assert_eq!(search("/plain.pdf", "figure"), (vec![], 0, 12, false));
        let (_, count, _, limited) = search("/long.pdf", "e");
        assert_eq!((count, limited), (MAX_MATCHES, true));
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
