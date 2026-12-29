//! What Harper may see, and which of its findings count.

use std::ops::Range;

use icu_normalizer::ComposingNormalizerBorrowed;
use unicode_segmentation::UnicodeSegmentation;

const WRAPPERS: &[char] = &[
    '(', ')', '[', ']', '{', '}', '<', '>', '"', '\'', '\u{201c}', '\u{201d}', '\u{2018}',
    '\u{2019}', ',', ';', ':', '!', '?',
];

const EXTENSIONS: &[&str] = &[
    "bib", "csv", "doc", "docx", "gz", "html", "jpg", "json", "md", "odt", "pdf", "png", "py",
    "rs", "sh", "svg", "tex", "toml", "tsv", "txt", "xlsx", "xml", "yaml", "zip",
];

const DOMAINS: &[&str] = &["br", "com", "edu", "gov", "io", "net", "org", "uk"];

const UNITS: &[&str] = &[
    "bp", "cm", "Da", "dL", "g", "h", "Hz", "IU", "kb", "kDa", "kg", "L", "mg", "min", "mL", "ml",
    "mm", "mmHg", "mmol", "mM", "mol", "ms", "ng", "nM", "nm", "nmol", "pg", "rpm", "s", "U", "µg",
    "µL", "µl", "µM", "µmol",
];

/// Byte ranges of `text` that no finding may touch.
pub(crate) fn skipped(text: &str) -> Vec<Range<usize>> {
    let mut skipped = Vec::new();
    let mut after_number = false;
    for token in text.split_whitespace() {
        let start = token.as_ptr() as usize - text.as_ptr() as usize;
        let core = token.trim_matches(WRAPPERS).trim_end_matches('.');
        let unit = after_number && core.split('/').all(|part| UNITS.contains(&part));
        after_number = core.ends_with(|c: char| c.is_ascii_digit());
        if unit || is_machine_text(core) {
            skipped.push(start..start + token.len());
            continue;
        }
        for word in core.split(['-', '/', '\u{2014}', '\u{2013}']) {
            // Acronyms, camelCase and forms such as pH or mRNA.
            if word.chars().skip(1).any(char::is_uppercase) {
                let start = word.as_ptr() as usize - text.as_ptr() as usize;
                skipped.push(start..start + word.len());
            }
        }
    }
    skipped
}

/// URLs, email, paths, file names, snake_case, quantities and gene-like names.
fn is_machine_text(token: &str) -> bool {
    let slashes = token.matches('/').count();
    let suffix = token.rsplit_once('.').map(|(_, suffix)| suffix);
    token.contains("://")
        || token.starts_with("www.")
        || token.contains(['@', '_', '\\'])
        || token.contains(|c: char| c.is_ascii_digit())
        || ["/", "~/", "./", "../"]
            .iter()
            .any(|p| token.starts_with(p))
        || slashes > 1
        || (slashes == 1 && token.contains('.'))
        || suffix.is_some_and(|s| EXTENSIONS.contains(&s) || DOMAINS.contains(&s))
}

/// Backtick spans, including fences. A run without a partner is plain text.
pub(crate) fn code(text: &str) -> Vec<Range<usize>> {
    let mut runs = Vec::new();
    let mut at = 0;
    while let Some(found) = text[at..].find('`') {
        let start = at + found;
        let length = text[start..].len() - text[start..].trim_start_matches('`').len();
        runs.push((start, length));
        at = start + length;
    }
    let mut spans = Vec::new();
    let mut next = 0;
    while next < runs.len() {
        let (start, length) = runs[next];
        if let Some(offset) = runs[next + 1..].iter().position(|run| run.1 == length) {
            next += offset + 1;
            spans.push(start..runs[next].0 + length);
        }
        next += 1;
    }
    spans
}

/// The part of a token that `skipped` judges.
fn core(text: &str, token: &Range<usize>) -> Range<usize> {
    let core = text[token.clone()]
        .trim_matches(WRAPPERS)
        .trim_end_matches('.');
    let start = core.as_ptr() as usize - text.as_ptr() as usize;
    start..start + core.len()
}

/// Whether a range cuts into machine text instead of covering all of it.
pub(crate) fn splits_token(text: &str, skipped: &[Range<usize>], range: &Range<usize>) -> bool {
    skipped
        .iter()
        .filter(|token| range.start < token.end && token.start < range.end)
        .map(|token| core(text, token))
        .any(|core| core.start < range.start || range.end < core.end)
}

/// Every place where `word` stands alone, from left to right.
pub(crate) fn whole_words<'a>(
    text: &'a str,
    word: &'a str,
) -> impl Iterator<Item = Range<usize>> + 'a {
    let joined = |c: Option<char>| c.is_some_and(char::is_alphanumeric);
    let (first, last) = (
        joined(word.chars().next()),
        joined(word.chars().next_back()),
    );
    text.match_indices(word)
        .map(|(start, found)| start..start + found.len())
        .filter(move |range| {
            !(first && joined(text[..range.start].chars().next_back()))
                && !(last && joined(text[range.end..].chars().next()))
        })
}

/// The text given to Harper: same byte length, hidden parts blanked out.
pub(crate) struct Masked {
    pub text: String,
    pub hidden: Vec<Range<usize>>,
    /// Hidden parts that stood for something, not for short markup.
    pub opaque: Vec<Range<usize>>,
}

/// `gaps` are sorted, disjoint and on character boundaries.
pub(crate) fn mask(text: &str, gaps: &[Range<usize>]) -> Masked {
    let mut bytes = text.as_bytes().to_vec();
    let (mut hidden, mut opaque) = (Vec::new(), Vec::new());
    for gap in gaps {
        for run in text[gap.clone()].split(char::is_whitespace) {
            if run.is_empty() {
                continue;
            }
            let start = run.as_ptr() as usize - text.as_ptr() as usize;
            let range = start..start + run.len();
            bytes[range.clone()].fill(b' ');
            // Digits are ignored by spelling and keep sentences in one piece.
            if run.len() > 2 {
                bytes[range.start + 1..range.end - 1].fill(b'0');
                opaque.push(range.clone());
            }
            hidden.push(range);
        }
    }
    Masked {
        // Whole characters were replaced by ASCII.
        text: String::from_utf8(bytes).expect("masking keeps UTF-8"),
        hidden,
        opaque,
    }
}

/// NFC text with a way back to the bytes it came from.
pub(crate) struct Normalized {
    pub text: String,
    /// (normalized, source) byte offsets of every grapheme boundary.
    boundaries: Vec<(usize, usize)>,
}

impl Normalized {
    pub fn new(source: &str) -> Self {
        let nfc = ComposingNormalizerBorrowed::new_nfc();
        let mut text = String::with_capacity(source.len());
        let mut boundaries = vec![(0, 0)];
        for (start, grapheme) in source.grapheme_indices(true) {
            text.push_str(&nfc.normalize(grapheme));
            boundaries.push((text.len(), start + grapheme.len()));
        }
        Self { text, boundaries }
    }

    /// `None` when either end would split a grapheme of the source.
    pub fn source(&self, range: Range<usize>) -> Option<Range<usize>> {
        let at = |byte| {
            let found = self.boundaries.binary_search_by_key(&byte, |b| b.0).ok()?;
            Some(self.boundaries[found].1)
        };
        Some(at(range.start)?..at(range.end)?)
    }
}

pub(crate) fn nfc(text: &str) -> String {
    ComposingNormalizerBorrowed::new_nfc()
        .normalize(text)
        .into_owned()
}

pub(crate) fn overlaps(ranges: &[Range<usize>], range: &Range<usize>) -> bool {
    ranges
        .iter()
        .any(|r| range.start < r.end && r.start < range.end)
}

/// Only whitespace lies between the range and one of these.
pub(crate) fn touches(text: &str, ranges: &[Range<usize>], range: &Range<usize>) -> bool {
    let blank = |from: usize, to: usize| {
        text.get(from..to)
            .is_some_and(|between| between.chars().all(char::is_whitespace))
    };
    ranges
        .iter()
        .any(|r| blank(range.end, r.start) || blank(r.end, range.start))
}

pub(crate) fn starts_sentence(before: &str) -> bool {
    // Also the markers that open a Markdown heading, list item or quote.
    let before = before
        .trim_end_matches(|c: char| c.is_whitespace() || "([{\"'\u{201c}\u{2018}*#->".contains(c));
    before.is_empty() || before.ends_with(['.', '!', '?'])
}

pub(crate) fn in_quotes(before: &str) -> bool {
    before.matches('"').count() % 2 == 1 || before.rfind('\u{201c}') > before.rfind('\u{201d}')
}
