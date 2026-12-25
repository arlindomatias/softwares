//! Work that waits for renders. It runs in steps of at most about one page.

use std::ops::ControlFlow;

use pdfium_render::prelude::{PdfAction, PdfRect};
use reader_core::protocol::{
    FromWorker, Glyph, Link, LinkTarget, MAX_MATCHES, OutlineItem, web_address,
};
use reader_core::{DocumentId, PageRect, RequestId, Revision};

use crate::documents::{Chapter, Document, Documents};
use crate::geometry::Target;
use crate::text::{PageText, Query, one_line};

const CHAPTERS_PER_STEP: usize = 64;

/// Limits for one page, so that a hostile file cannot fill a frame.
const MAX_LINKS: usize = 10_000;
const MAX_LINK_TEXT: usize = 300;
const MAX_GLYPHS: usize = 250_000;
/// Characters compared with link areas in one step. Renders wait for a step.
const MAX_COMPARED: usize = 250_000;

pub struct Job {
    pub document: DocumentId,
    pub revision: Revision,
    pub task: Task,
}

pub enum Task {
    /// The chapters read so far, and whether these are all.
    Outline(Vec<Chapter>, bool),
    Properties,
    /// The page, its links once they are read, and how many have their text.
    Links(u32, Option<Vec<FoundLink>>, usize),
    /// The page.
    Text(u32),
    Search(Search),
}

pub struct FoundLink {
    bounds: PdfRect,
    rect: PageRect,
    text: String,
    target: Found,
}

#[derive(Clone, PartialEq)]
enum Found {
    Page(Target),
    Web(String),
}

impl Found {
    fn page(&self) -> Option<Target> {
        match self {
            Self::Page(target) => Some(*target),
            Self::Web(_) => None,
        }
    }
}

pub struct Search {
    pub request: RequestId,
    query: Query,
    first_page: u32,
    pages_done: u32,
    pages_without_text: u32,
    matches: usize,
    limited: bool,
}

impl Search {
    pub fn new(request: RequestId, query: &str, first_page: u32) -> Self {
        Self {
            request,
            query: Query::new(query),
            first_page,
            pages_done: 0,
            pages_without_text: 0,
            matches: 0,
            limited: false,
        }
    }

    /// Searches one page. Breaks when the search is over.
    fn step(
        &mut self,
        document: Option<&mut Document>,
    ) -> ControlFlow<FromWorker, Option<FromWorker>> {
        let next = document.filter(|d| {
            !self.limited && !self.query.is_empty() && self.pages_done < d.page_count()
        });
        let Some(document) = next else {
            return ControlFlow::Break(FromWorker::SearchDone {
                request: self.request,
                pages_without_text: self.pages_without_text,
                limited: self.limited,
            });
        };
        let count = document.page_count();
        let first = u64::from(self.first_page);
        let page = ((first + u64::from(self.pages_done)) % u64::from(count)) as u32;
        self.pages_done += 1;

        let limit = MAX_MATCHES - self.matches;
        let found = document.with_page(page, |page, page_box| {
            let pdf_text = page.text().ok()?;
            let chars = pdf_text.chars();
            let text = PageText::new(&chars);
            let found = text.search(&self.query, limit, &chars, page_box);
            Some((found, text.is_usable()))
        });
        let ((matches, limited), usable) = found.flatten().unwrap_or_default();
        self.pages_without_text += u32::from(!usable);
        self.matches += matches.len();
        self.limited = limited;
        let request = self.request;
        ControlFlow::Continue((!matches.is_empty()).then_some(FromWorker::Found {
            request,
            page,
            matches,
        }))
    }
}

impl Job {
    /// Does one step. Breaks with the last answer. A document that was closed or
    /// opened again ends the job.
    pub fn step(
        &mut self,
        documents: &mut Documents,
    ) -> ControlFlow<FromWorker, Option<FromWorker>> {
        let (document, revision) = (self.document, self.revision);
        let open = documents.get(document, revision);
        match &mut self.task {
            Task::Search(search) => search.step(open),
            Task::Text(page) => ControlFlow::Break(FromWorker::Text {
                document,
                revision,
                page: *page,
                glyphs: open.map_or_else(Vec::new, |open| read_glyphs(open, *page)),
            }),
            Task::Outline(chapters, complete) => {
                let mut items = Vec::new();
                let mut labels = Vec::new();
                if let Some(open) = open {
                    if !*complete {
                        let more = open.chapters(chapters.len(), CHAPTERS_PER_STEP);
                        *complete = more.len() < CHAPTERS_PER_STEP;
                        chapters.extend(more);
                        return ControlFlow::Continue(None);
                    }
                    if open.load_target(chapters.iter().filter_map(|c| c.2)) {
                        return ControlFlow::Continue(None);
                    }
                    let item = |(title, depth, target): Chapter| OutlineItem {
                        title,
                        depth,
                        destination: target.map(|t| open.destination(&t)),
                    };
                    items = chapters.drain(..).map(item).collect();
                    labels = open.labels().to_vec();
                }
                ControlFlow::Break(FromWorker::Outline {
                    document,
                    revision,
                    items,
                    labels,
                })
            }
            Task::Properties => ControlFlow::Break(FromWorker::Properties {
                document,
                revision,
                properties: open.map(|open| open.properties()).unwrap_or_default(),
            }),
            Task::Links(page, found, named) => {
                let mut links = Vec::new();
                if let Some(open) = open {
                    let found = found.get_or_insert_with(|| read_links(open, *page));
                    if *named < found.len() {
                        *named += read_text(open, *page, &mut found[*named..]);
                        return ControlFlow::Continue(None);
                    }
                    if open.load_target(found.iter().filter_map(|l| l.target.page())) {
                        return ControlFlow::Continue(None);
                    }
                    let link = |link: FoundLink| Link {
                        rect: link.rect,
                        target: match link.target {
                            Found::Page(target) => LinkTarget::Page(open.destination(&target)),
                            Found::Web(address) => LinkTarget::Web(address),
                        },
                        text: link.text,
                    };
                    links = found.drain(..).map(link).collect();
                }
                ControlFlow::Break(FromWorker::Links {
                    document,
                    revision,
                    page: *page,
                    links,
                })
            }
        }
    }
}

fn read_glyphs(document: &mut Document, page: u32) -> Vec<Glyph> {
    let glyphs = document.with_page(page, |page, page_box| {
        let pdf_text = page.text().ok()?;
        let chars = pdf_text.chars();
        let text = PageText::new(&chars);
        let usable = text.is_usable();
        usable.then(|| text.glyphs(MAX_GLYPHS, &chars, page_box))
    });
    glyphs.flatten().unwrap_or_default()
}

fn read_links(document: &mut Document, page: u32) -> Vec<FoundLink> {
    let pages = document.page_count();
    let links = document.with_page(page, |page, page_box| {
        let mut links: Vec<FoundLink> = Vec::new();
        for link in page.links().iter().take(MAX_LINKS) {
            let target = match link.action() {
                Some(PdfAction::Uri(action)) => {
                    let address = action.uri().unwrap_or_default();
                    web_address(&address).map(|address| Found::Web(address.into()))
                }
                action => Target::new(action, link.destination(), pages).map(Found::Page),
            };
            let Some((target, bounds)) = target.zip(link.rect().ok()) else {
                continue;
            };
            let Some(rect) = page_box.rect(&bounds) else {
                continue;
            };
            // `pdfium-render` repeats a link that follows another annotation.
            if (links.last()).is_none_or(|l| l.bounds != bounds || l.target != target) {
                links.push(FoundLink {
                    bounds,
                    rect,
                    text: String::new(),
                    target,
                });
            }
        }
        links
    });
    links.unwrap_or_default()
}

/// Reads the text of the first links. Returns how many are done.
fn read_text(document: &mut Document, page: u32, links: &mut [FoundLink]) -> usize {
    let done = document.with_page(page, |page, _| {
        let pdf_text = page.text().ok()?;
        let chars = pdf_text.chars();
        let text = PageText::new(&chars);
        let centers = text.centers(&chars);
        let count = (MAX_COMPARED / centers.len().max(1)).clamp(1, links.len());
        for link in &mut links[..count] {
            link.text = one_line(&text.inside(&link.bounds, &centers), MAX_LINK_TEXT);
        }
        Some(count)
    });
    // Links without readable text stay unnamed.
    done.flatten().unwrap_or(links.len())
}
