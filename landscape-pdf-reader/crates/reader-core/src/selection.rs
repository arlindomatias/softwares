//! Selected text. A position in the text of a page is a caret between two glyphs.

use std::ops::Range;

use crate::PageRect;
use crate::protocol::{Glyph, SOFT_HYPHEN};

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Caret {
    pub page: u32,
    /// The glyphs of the page before the caret.
    pub index: usize,
}

/// The text between two carets. `end` is not before `start`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Selection {
    pub start: Caret,
    pub end: Caret,
}

impl Selection {
    /// `None` when nothing is between the carets.
    pub fn new(a: Caret, b: Caret) -> Option<Self> {
        (a != b).then(|| Self {
            start: a.min(b),
            end: a.max(b),
        })
    }

    pub fn pages(&self) -> std::ops::RangeInclusive<u32> {
        self.start.page..=self.end.page
    }

    /// The selected glyphs of a page that has `count` of them.
    pub fn on_page(&self, page: u32, count: usize) -> Range<usize> {
        if !self.pages().contains(&page) {
            return 0..0;
        }
        let first = if page == self.start.page {
            self.start.index
        } else {
            0
        };
        let last = if page == self.end.page {
            self.end.index
        } else {
            count
        };
        first.min(count)..last.min(count)
    }
}

/// The glyphs of each line that has a visible one.
fn lines(glyphs: &[Glyph]) -> impl Iterator<Item = (Range<usize>, PageRect)> {
    let mut start = 0;
    glyphs
        .chunk_by(|a, b| a.line == b.line)
        .filter_map(move |line| {
            let range = start..start + line.len();
            start = range.end;
            let all = line.iter().filter_map(|glyph| glyph.rect).reduce(join)?;
            Some((range, all))
        })
}

fn join(a: PageRect, b: PageRect) -> PageRect {
    PageRect {
        left: a.left.min(b.left),
        top: a.top.min(b.top),
        right: a.right.max(b.right),
        bottom: a.bottom.max(b.bottom),
    }
}

/// `line` as wide as the lines before and after it in the same paragraph. The end
/// of a short line then belongs to it and not to a longer line nearby.
fn widened(lines: &[(Range<usize>, PageRect)], index: usize) -> PageRect {
    let line = lines[index].1;
    let height = line.bottom - line.top;
    let mut wide = line;
    let near = lines[index.saturating_sub(1)..]
        .iter()
        .take(if index == 0 { 2 } else { 3 });
    for (_, other) in near {
        let gap = (other.top - line.bottom).max(line.top - other.bottom);
        if gap <= height && other.left < line.right && other.right > line.left {
            wide.left = wide.left.min(other.left);
            wide.right = wide.right.max(other.right);
        }
    }
    wide
}

/// The caret nearest to a point of the page. `None` when the page has no text.
pub fn caret_at(glyphs: &[Glyph], x: f32, y: f32) -> Option<usize> {
    let distance = |rect: &PageRect| {
        let dx = (rect.left - x).max(x - rect.right).max(0.0);
        let dy = (rect.top - y).max(y - rect.bottom).max(0.0);
        dx * dx + dy * dy
    };
    let lines: Vec<_> = lines(glyphs).collect();
    let nearest = (0..lines.len()).min_by(|a, b| {
        let wide = |index: &usize| distance(&widened(&lines, *index));
        let exact = |index: &usize| distance(&lines[*index].1);
        wide(a)
            .total_cmp(&wide(b))
            .then_with(|| exact(a).total_cmp(&exact(b)))
    });
    let line = lines[nearest?].0.clone();
    let visible = |index: &usize| glyphs[*index].char != ' ' && glyphs[*index].rect.is_some();
    let after = |index: &usize| {
        let rect = glyphs[*index].rect;
        rect.is_some_and(|rect| (rect.left + rect.right) / 2.0 > x)
    };
    let next = line.clone().filter(visible).find(after);
    next.or_else(|| line.rev().find(visible).map(|last| last + 1))
}

/// One rectangle for each line of the selected glyphs.
pub fn rects(glyphs: &[Glyph], range: Range<usize>) -> Vec<PageRect> {
    lines(&glyphs[range]).map(|(_, rect)| rect).collect()
}

/// The selected text. Lines stay lines, and a word split by a hyphen is joined.
pub fn text(glyphs: &[Glyph], range: Range<usize>) -> String {
    let mut text = String::new();
    let mut last: Option<&Glyph> = None;
    for glyph in &glyphs[range] {
        if let Some(last) = last
            && last.line != glyph.line
            && last.char != SOFT_HYPHEN
        {
            text.truncate(text.trim_end_matches(' ').len());
            text.push('\n');
        }
        if glyph.char != SOFT_HYPHEN {
            text.push(glyph.char);
        }
        last = Some(glyph);
    }
    text
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Letters of 10 by 10 points. `|` starts a line 20 points lower.
    fn page(content: &str, left: f32) -> Vec<Glyph> {
        let mut glyphs = Vec::new();
        for (line, content) in content.split('|').enumerate() {
            for (column, char) in content.chars().enumerate() {
                let (x, y) = (left + column as f32 * 10.0, line as f32 * 20.0);
                let rect = PageRect {
                    left: x,
                    top: y,
                    right: x + 10.0,
                    bottom: y + 10.0,
                };
                glyphs.push(Glyph {
                    char: if char == '~' { SOFT_HYPHEN } else { char },
                    line: line as u32,
                    rect: (char != ' ').then_some(rect),
                });
            }
        }
        glyphs
    }

    fn caret(page: u32, index: usize) -> Caret {
        Caret { page, index }
    }

    #[test]
    fn a_caret_is_between_the_nearest_letters() {
        let page = page("one two|end ", 0.0);
        assert_eq!(caret_at(&page, 4.0, 5.0), Some(0));
        assert_eq!(caret_at(&page, 6.0, 5.0), Some(1));
        assert_eq!(caret_at(&page, -50.0, 5.0), Some(0));
        assert_eq!(caret_at(&page, 500.0, 5.0), Some(7));
        assert_eq!(caret_at(&page, 0.0, 14.0), Some(0));
        assert_eq!(caret_at(&page, 0.0, 16.0), Some(7));
        // Beside a short line, the longer line above is nearer.
        assert_eq!(caret_at(&page, 69.0, 19.0), Some(10));
        // The space at the end of a line is not part of it.
        assert_eq!(caret_at(&page, 500.0, 500.0), Some(10));
        assert_eq!(caret_at(&[], 0.0, 0.0), None);
    }

    #[test]
    fn columns_beside_each_other_stay_apart() {
        let mut glyphs = page("aaa|bbb", 0.0);
        let mut second = page("ccc|ddd", 100.0);
        second.iter_mut().for_each(|glyph| glyph.line += 2);
        glyphs.extend(second);
        assert_eq!(caret_at(&glyphs, 101.0, 25.0), Some(9));
        assert_eq!(caret_at(&glyphs, 40.0, 25.0), Some(6));
        let selected = Selection::new(caret(0, 9), caret(0, 6)).unwrap();
        assert_eq!(text(&glyphs, selected.on_page(0, 12)), "ccc");
    }

    #[test]
    fn a_selection_covers_whole_pages_between_its_ends() {
        let selection = Selection::new(caret(3, 2), caret(1, 5)).unwrap();
        assert_eq!(selection.on_page(0, 9), 0..0);
        assert_eq!(selection.on_page(1, 9), 5..9);
        assert_eq!(selection.on_page(2, 9), 0..9);
        assert_eq!(selection.on_page(3, 9), 0..2);
        assert_eq!(Selection::new(caret(1, 5), caret(1, 5)), None);
    }

    #[test]
    fn lines_are_kept_and_split_words_are_joined() {
        let page = page("a learn~|ing rate |ação", 0.0);
        assert_eq!(text(&page, 0..page.len()), "a learning rate\nação");
        assert_eq!(text(&page, 2..7), "learn");
        assert_eq!(rects(&page, 2..11).len(), 2);
        assert_eq!(rects(&page, 2..4)[0].right, 40.0);
        assert!(rects(&page, 1..2).is_empty());
    }
}
