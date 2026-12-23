//! Text matching on the characters PDFium extracts from a page.
//!
//! PDFium has its own search, but `pdfium-render` does not say where in the
//! text a match is, so there would be no context to show.

use std::ops::Range;

use pdfium_render::prelude::*;
use reader_core::PageRect;
use reader_core::protocol::{self, Match, SOFT_HYPHEN};

use crate::geometry::PageBox;

const CONTEXT: usize = 40;

/// PDFium reports this character for a hyphen that splits a word between lines.
/// No line break follows it.
const SPLIT_HYPHEN: u32 = 2;

#[derive(Clone, Copy)]
struct Glyph {
    /// PDFium's index of the character.
    index: usize,
    /// White space is one `' '`, and a split hyphen is `None`.
    char: Option<char>,
    line: u32,
}

#[derive(Default)]
pub struct PageText {
    glyphs: Vec<Glyph>,
}

impl PageText {
    pub fn new(chars: &PdfPageTextChars) -> Self {
        let chars = chars.iter().map(|char| {
            let code = char.unicode_value();
            let split = code == SPLIT_HYPHEN && char.is_hyphen().unwrap_or(false);
            (code, split)
        });
        Self::from_codes(chars)
    }

    fn from_codes(codes: impl Iterator<Item = (u32, bool)>) -> Self {
        let mut glyphs: Vec<Glyph> = Vec::new();
        let mut line = 0;
        for (index, (code, split)) in codes.enumerate() {
            let char = match char::from_u32(code) {
                _ if split => None,
                Some(c) if c.is_whitespace() || c.is_control() => Some(' '),
                Some(c) => Some(c),
                None => Some(char::REPLACEMENT_CHARACTER),
            };
            let repeated = glyphs.last().is_none_or(|g| g.char == Some(' '));
            if char != Some(' ') || !repeated {
                glyphs.push(Glyph { index, char, line });
            }
            if split || code == u32::from('\n') || code == u32::from('\r') {
                line += 1;
            }
        }
        Self { glyphs }
    }

    pub fn is_usable(&self) -> bool {
        self.glyphs
            .iter()
            .any(|g| g.char.is_some_and(char::is_alphanumeric))
    }

    /// At most `limit` matches, and whether there are more.
    pub fn search(
        &self,
        query: &Query,
        limit: usize,
        chars: &PdfPageTextChars,
        page: &PageBox,
    ) -> (Vec<Match>, bool) {
        let mut matches = Vec::new();
        for range in self.find(query) {
            let rects = self.rects(range.clone(), chars, page);
            // Text outside the crop box is never displayed.
            if rects.is_empty() {
                continue;
            }
            if matches.len() == limit {
                return (matches, true);
            }
            matches.push(Match {
                rects,
                before: self.before(range.start),
                text: string(&self.glyphs[range.clone()]),
                after: self.after(range.end),
            });
        }
        (matches, false)
    }

    /// The first `limit` characters and where they are displayed.
    pub fn glyphs(
        &self,
        limit: usize,
        chars: &PdfPageTextChars,
        page: &PageBox,
    ) -> Vec<protocol::Glyph> {
        let glyph = |glyph: &Glyph| protocol::Glyph {
            char: glyph.char.unwrap_or(SOFT_HYPHEN),
            line: glyph.line,
            rect: Self::rect(glyph, chars, page),
        };
        self.glyphs.iter().take(limit).map(glyph).collect()
    }

    /// `None` for white space and for a character outside the crop box.
    fn rect(glyph: &Glyph, chars: &PdfPageTextChars, page: &PageBox) -> Option<PageRect> {
        if glyph.char == Some(' ') {
            return None;
        }
        page.rect(&chars.get(glyph.index).ok()?.loose_bounds().ok()?)
    }

    /// Glyph ranges that match, without overlaps.
    fn find(&self, query: &Query) -> Vec<Range<usize>> {
        let mut folded = Vec::with_capacity(self.glyphs.len());
        for (index, glyph) in self.glyphs.iter().enumerate() {
            match glyph.char {
                Some(char) => fold(char, index, &mut folded),
                None => folded.push((None, index)),
            }
        }
        let mut found = Vec::new();
        let mut start = 0;
        while start < folded.len() && !query.0.is_empty() {
            let Some(end) = match_at(&folded, start, &query.0) else {
                start += 1;
                continue;
            };
            let last = folded[end - 1].1 + 1;
            let next = folded.get(end).map_or(self.glyphs.len(), |f| f.1);
            found.push(folded[start].1..last.max(next));
            start = end;
        }
        found
    }

    fn rects(
        &self,
        range: Range<usize>,
        chars: &PdfPageTextChars,
        page: &PageBox,
    ) -> Vec<PageRect> {
        let mut rects: Vec<(u32, PageRect)> = Vec::new();
        for glyph in &self.glyphs[range] {
            let Some(rect) = Self::rect(glyph, chars, page) else {
                continue;
            };
            match rects.last_mut() {
                Some((line, all)) if *line == glyph.line => {
                    all.left = all.left.min(rect.left);
                    all.top = all.top.min(rect.top);
                    all.right = all.right.max(rect.right);
                    all.bottom = all.bottom.max(rect.bottom);
                }
                _ => rects.push((glyph.line, rect)),
            }
        }
        rects.into_iter().map(|(_, rect)| rect).collect()
    }

    fn before(&self, end: usize) -> String {
        let start = end.saturating_sub(CONTEXT);
        let text = string(&self.glyphs[start..end]);
        if start == 0 || self.glyphs[start - 1].char == Some(' ') {
            return text;
        }
        match text.split_once(' ') {
            Some((_, words)) if !words.is_empty() => words.into(),
            _ => text,
        }
    }

    fn after(&self, start: usize) -> String {
        let end = self.glyphs.len().min(start + CONTEXT);
        let text = string(&self.glyphs[start..end]);
        if self.glyphs.get(end).is_none_or(|g| g.char == Some(' ')) {
            return text;
        }
        match text.rsplit_once(' ') {
            Some((words, _)) if !words.is_empty() => words.into(),
            _ => text,
        }
    }

    /// The middle of every visible character, in PDF coordinates.
    pub fn centers(&self, chars: &PdfPageTextChars) -> Vec<Option<(PdfPoints, PdfPoints)>> {
        let center = |glyph: &Glyph| {
            let bounds = chars.get(glyph.index).ok()?.loose_bounds().ok()?;
            Some((
                (bounds.left() + bounds.right()) / 2.0,
                (bounds.bottom() + bounds.top()) / 2.0,
            ))
        };
        self.glyphs.iter().map(center).collect()
    }

    /// The text whose `centers` are inside `rect`.
    pub fn inside(&self, rect: &PdfRect, centers: &[Option<(PdfPoints, PdfPoints)>]) -> String {
        let mut text = String::new();
        let mut space = false;
        for (glyph, center) in self.glyphs.iter().zip(centers) {
            match glyph.char {
                Some(' ') => space = true,
                Some(char) if center.is_some_and(|(x, y)| rect.contains(x, y)) => {
                    if space && !text.is_empty() {
                        text.push(' ');
                    }
                    space = false;
                    text.push(char);
                }
                _ => {}
            }
        }
        text
    }
}

fn string(glyphs: &[Glyph]) -> String {
    glyphs.iter().filter_map(|g| g.char).collect()
}

/// A search text prepared for matching. It can be empty.
pub struct Query(Vec<char>);

impl Query {
    pub fn new(query: &str) -> Self {
        let mut folded = Vec::new();
        for (index, char) in one_line(query, usize::MAX).chars().enumerate() {
            fold(char, index, &mut folded);
        }
        Self(folded.into_iter().filter_map(|(char, _)| char).collect())
    }

    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}

/// Where a match that starts at `start` ends. A split hyphen in the text, which
/// is `None`, can match a hyphen of the query or nothing.
fn match_at(text: &[(Option<char>, usize)], start: usize, query: &[char]) -> Option<usize> {
    let mut position = start;
    for (index, &wanted) in query.iter().enumerate() {
        if index > 0 && wanted != '-' && text.get(position)?.0.is_none() {
            position += 1;
        }
        let char = text.get(position)?.0;
        if char != Some(wanted) && !(char.is_none() && wanted == '-') {
            return None;
        }
        position += 1;
    }
    Some(position)
}

/// Adds the lower case of `char`. A combining accent joins the letter before it.
fn fold(char: char, index: usize, folded: &mut Vec<(Option<char>, usize)>) {
    const ACCENTS: [(char, &str, &str); 8] = [
        ('\u{300}', "aeiou", "àèìòù"),
        ('\u{301}', "aeiouyc", "áéíóúýć"),
        ('\u{302}', "aeiou", "âêîôû"),
        ('\u{303}', "aon", "ãõñ"),
        ('\u{308}', "aeiouy", "äëïöüÿ"),
        ('\u{30a}', "au", "åů"),
        ('\u{30c}', "cszern", "čšžěřň"),
        ('\u{327}', "cs", "çş"),
    ];
    if let Some((_, letters, accented)) = ACCENTS.iter().find(|a| a.0 == char)
        && let Some((Some(last), _)) = folded.last_mut()
        && let Some(position) = letters.chars().position(|c| c == *last)
    {
        *last = accented.chars().nth(position).unwrap_or(*last);
        return;
    }
    folded.extend(char.to_lowercase().map(|c| (Some(c), index)));
}

/// `text` on one line, with at most `limit` characters.
pub fn one_line(text: &str, limit: usize) -> String {
    let spaced = text.replace(char::is_control, " ");
    let words: Vec<&str> = spaced.split_whitespace().collect();
    words.join(" ").chars().take(limit).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    /// `~` stands for a split hyphen.
    fn page(text: &str) -> PageText {
        PageText::from_codes(text.chars().map(|c| match c {
            '~' => (SPLIT_HYPHEN, true),
            c => (u32::from(c), false),
        }))
    }

    fn find(text: &str, query: &str) -> Vec<String> {
        let page = page(text);
        let ranges = page.find(&Query::new(query));
        ranges
            .into_iter()
            .map(|r| string(&page.glyphs[r]))
            .collect()
    }

    #[test]
    fn matching_ignores_case_and_white_space() {
        assert_eq!(
            find("Deep\r\nResidual  nets", " residual \n NETS "),
            ["Residual nets"]
        );
        assert_eq!(find("Deep\r\nResidual", "deep residual"), ["Deep Residual"]);
        assert_eq!(find("aaaa aa", "aa"), ["aa", "aa", "aa"]);
        assert!(find("text", " \n").is_empty());
        assert!(find("text", "text and more").is_empty());
        assert!(find("", "a").is_empty());
    }

    #[test]
    fn split_words_match_with_and_without_the_hyphen() {
        assert_eq!(find("a learn~ing rate", "learning"), ["learning"]);
        assert_eq!(find("a well~known rate", "WELL-KNOWN"), ["wellknown"]);
        assert_eq!(find("a learn~ing rate", "learn"), ["learn"]);
        assert_eq!(find("a learn~ing rate", "ing"), ["ing"]);
    }

    #[test]
    fn accents_match_in_both_forms_and_cases() {
        assert_eq!(find("A SEÇÃO 2", "seção"), ["SEÇÃO"]);
        assert_eq!(
            find("a sec\u{327}a\u{303}o 2", "SEÇÃO"),
            ["sec\u{327}a\u{303}o"]
        );
        assert_eq!(find("ação", "ac\u{327}a\u{303}o"), ["ação"]);
        assert!(find("ação", "acao").is_empty());
        assert_eq!(find("İstanbul x\u{338}=y", "i"), ["İ"]);
    }

    #[test]
    fn context_has_whole_words() {
        let words = "alpha beta gamma delta epsilon zeta etas theta";
        let page = page(&format!("{words} Ünit {words}"));
        let found = page.find(&Query::new("ünit"));
        assert_eq!(
            page.before(found[0].start),
            "gamma delta epsilon zeta etas theta "
        );
        assert_eq!(
            page.after(found[0].end),
            " alpha beta gamma delta epsilon zeta"
        );
        assert_eq!(page.before(5), "alpha");
        assert_eq!(page.after(page.glyphs.len()), "");
        let long = self::page(&"é".repeat(100));
        assert_eq!(long.before(90), "é".repeat(CONTEXT));
        assert_eq!(long.after(10), "é".repeat(CONTEXT));
    }

    #[test]
    fn symbols_alone_are_not_usable_text() {
        assert!(page("1").is_usable());
        assert!(!page(" \u{1} -\u{fffd}").is_usable());
    }
}
