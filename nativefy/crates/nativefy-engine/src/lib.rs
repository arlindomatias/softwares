//! Audit surface for harper-core. See docs/HARPER_AUDIT.md.

use std::ops::Range;

use harper_core::linting::{LintGroup, Suggestion};
use harper_core::spell::FstDictionary;
use harper_core::{Document, Span, parsers::PlainEnglish};

pub use harper_core::Dialect;

#[derive(Debug)]
pub struct Finding {
    pub rule: String,
    pub range: Range<usize>,
    pub replacements: Vec<String>,
}

pub fn check(text: &str, dialect: Dialect) -> Vec<Finding> {
    let dictionary = FstDictionary::curated();
    let document = Document::new(text, &PlainEnglish, &dictionary);
    let mut group = LintGroup::new_curated(dictionary, dialect);
    let mut findings = Vec::new();
    for (rule, lints) in group.organized_lints(&document) {
        for lint in lints {
            let flagged: String = lint
                .span
                .get_content(document.get_source())
                .iter()
                .collect();
            findings.push(Finding {
                rule: rule.clone(),
                range: byte_range(text, lint.span),
                replacements: lint
                    .suggestions
                    .iter()
                    .map(|s| match s {
                        Suggestion::ReplaceWith(new) => new.iter().collect(),
                        Suggestion::InsertAfter(new) => {
                            flagged.clone() + &new.iter().collect::<String>()
                        }
                        Suggestion::Remove => String::new(),
                    })
                    .collect(),
            });
        }
    }
    findings.sort_by_key(|f| f.range.start);
    findings
}

/// Harper counts Unicode scalar values with an exclusive end. Rust slices bytes.
pub fn byte_range(text: &str, span: Span<char>) -> Range<usize> {
    let offset = |chars| {
        text.char_indices()
            .nth(chars)
            .map_or(text.len(), |(byte, _)| byte)
    };
    offset(span.start)..offset(span.end)
}
