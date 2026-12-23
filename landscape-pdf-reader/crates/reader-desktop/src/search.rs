//! Search results of one document.

use std::collections::BTreeMap;

use reader_core::RequestId;
use reader_core::protocol::Match;

/// A match: its page and its place in that page's list.
pub type Place = (u32, usize);

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Status {
    Running,
    /// Ended by the reader or by a search in another document.
    Stopped,
    Done {
        pages_without_text: u32,
        limited: bool,
    },
}

pub struct Search {
    pub query: String,
    pub request: RequestId,
    pub status: Status,
    pub pages: BTreeMap<u32, Vec<Match>>,
    pub current: Option<Place>,
}

/// One line of the result list.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Line {
    Page(u32),
    Match(Place),
}

impl Search {
    pub fn new(query: String, request: RequestId) -> Self {
        Self {
            query,
            request,
            status: Status::Running,
            pages: BTreeMap::new(),
            current: None,
        }
    }

    pub fn count(&self) -> usize {
        self.pages.values().map(Vec::len).sum()
    }

    pub fn get(&self, (page, index): Place) -> Option<&Match> {
        self.pages.get(&page)?.get(index)
    }

    /// The next or previous match in page order, wrapping around. Without a
    /// current match it starts at `page`.
    pub fn step(&self, page: u32, forward: bool) -> Option<Place> {
        let places = |(page, matches): (&u32, &Vec<Match>)| {
            let page = *page;
            (0..matches.len()).map(move |index| (page, index))
        };
        let mut all = self.pages.iter().flat_map(places);
        if forward {
            let next = |place: &Place| match self.current {
                Some(current) => *place > current,
                None => place.0 >= page,
            };
            all.clone().find(next).or_else(|| all.next())
        } else {
            let limit = self.current.unwrap_or((page, 0));
            let previous = all.clone().take_while(|place| *place < limit).last();
            previous.or_else(|| all.last())
        }
    }

    pub fn lines(&self) -> Vec<Line> {
        let mut lines = Vec::new();
        for (page, matches) in &self.pages {
            lines.push(Line::Page(*page));
            lines.extend((0..matches.len()).map(|index| Line::Match((*page, index))));
        }
        lines
    }

    pub fn summary(&self) -> String {
        let count = match self.count() {
            0 => "No matches".into(),
            1 => "1 match".into(),
            count => format!("{count} matches"),
        };
        match self.status {
            Status::Running if self.pages.is_empty() => "Searching...".into(),
            Status::Running => format!("{count}, searching..."),
            Status::Stopped => format!("{count}, search stopped"),
            Status::Done { .. } => count,
        }
    }

    /// What the reader must know about an incomplete search.
    pub fn note(&self) -> Option<String> {
        let Status::Done {
            pages_without_text,
            limited,
        } = self.status
        else {
            return None;
        };
        let mut notes = Vec::new();
        if limited {
            notes.push(format!("Only the first {} are listed.", self.count()));
        }
        match pages_without_text {
            0 => {}
            1 => notes.push("1 page has no text to search.".into()),
            pages => notes.push(format!("{pages} pages have no text to search.")),
        }
        (!notes.is_empty()).then(|| notes.join(" "))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn search(pages: &[(u32, usize)]) -> Search {
        let found = Match {
            rects: Vec::new(),
            before: String::new(),
            text: "a".into(),
            after: String::new(),
        };
        let mut search = Search::new("a".into(), RequestId(1));
        for (page, count) in pages {
            search.pages.insert(*page, vec![found.clone(); *count]);
        }
        search
    }

    #[test]
    fn matches_are_stepped_in_page_order_and_wrap() {
        let mut search = search(&[(2, 2), (5, 1)]);
        assert_eq!(search.step(3, true), Some((5, 0)));
        assert_eq!(search.step(3, false), Some((2, 1)));
        assert_eq!(search.step(9, true), Some((2, 0)));
        for expected in [(2, 0), (2, 1), (5, 0), (2, 0)] {
            search.current = search.step(0, true);
            assert_eq!(search.current, Some(expected));
        }
        for expected in [(5, 0), (2, 1), (2, 0)] {
            search.current = search.step(0, false);
            assert_eq!(search.current, Some(expected));
        }
        assert_eq!(self::search(&[]).step(0, true), None);
    }

    #[test]
    fn lines_are_grouped_by_page() {
        let lines = search(&[(2, 2), (5, 1)]).lines();
        let expected = [
            Line::Page(2),
            Line::Match((2, 0)),
            Line::Match((2, 1)),
            Line::Page(5),
            Line::Match((5, 0)),
        ];
        assert_eq!(lines, expected);
    }

    #[test]
    fn the_summary_tells_progress_and_limits() {
        let mut found = search(&[(2, 2)]);
        assert_eq!(found.summary(), "2 matches, searching...");
        assert_eq!(found.note(), None);
        found.status = Status::Done {
            pages_without_text: 1,
            limited: true,
        };
        assert_eq!(found.summary(), "2 matches");
        let note = "Only the first 2 are listed. 1 page has no text to search.";
        assert_eq!(found.note().as_deref(), Some(note));
        assert_eq!(search(&[]).summary(), "Searching...");
    }
}
