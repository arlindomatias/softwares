//! NAT-005 experiment. It grants no production write support.

use std::collections::BTreeMap;
use std::ops::Range;

pub mod docx;
pub mod fixtures;
pub mod odt;
pub mod package;
pub mod tex;
mod xml;

#[derive(Debug, Clone, PartialEq)]
pub struct Segment {
    pub part: String,
    /// Byte range in the source of `part`. Empty for synthetic text.
    pub src: Range<usize>,
    pub text: String,
    /// `None` means safe to edit.
    pub blocked: Option<&'static str>,
    /// One correction may only span segments of one group.
    pub group: usize,
    pub boundary: &'static str,
}

#[derive(Debug, Default)]
pub struct Projection {
    pub segments: Vec<Segment>,
    pub parts: BTreeMap<String, String>,
}

/// Replace `range` of the part source with `text`, a plain unescaped string.
#[derive(Debug, Clone, PartialEq)]
pub struct Patch {
    pub part: String,
    pub range: Range<usize>,
    pub text: String,
}

impl Projection {
    pub fn visible(&self) -> String {
        self.segments.iter().map(|s| s.text.as_str()).collect()
    }

    /// Safe and blocked ranges in order, with equal neighbors merged.
    pub fn ranges(&self) -> Vec<(Option<&'static str>, String)> {
        let mut out: Vec<(Option<&'static str>, String)> = Vec::new();
        let mut group = None;
        for s in &self.segments {
            match out.last_mut() {
                Some(last) if last.0 == s.blocked && group == Some(s.group) => {
                    last.1.push_str(&s.text)
                }
                _ => out.push((s.blocked, s.text.clone())),
            }
            group = Some(s.group);
        }
        out
    }

    /// Visible range of the only occurrence of `needle`.
    pub fn find(&self, needle: &str) -> Result<Range<usize>, &'static str> {
        let visible = self.visible();
        let mut hits = visible.match_indices(needle);
        match (hits.next(), hits.next()) {
            (Some((at, _)), None) => Ok(at..at + needle.len()),
            (None, _) => Err("text not found"),
            _ => Err("text is ambiguous"),
        }
    }

    /// Map one correction of a visible range to source patches, or say why not.
    pub fn map(&self, range: Range<usize>, text: &str) -> Result<Vec<Patch>, &'static str> {
        let visible = self.visible();
        if range.is_empty() || visible.get(range.clone()).is_none() {
            return Err("invalid range");
        }
        if text.chars().any(char::is_control) {
            return Err("replacement has a line break or control character");
        }
        // Not full grapheme segmentation. It catches combining marks and joiners.
        let joins =
            |c: char| matches!(c, '\u{300}'..='\u{36f}' | '\u{200d}' | '\u{fe00}'..='\u{fe0f}');
        if visible[range.start..].starts_with(joins) || visible[range.end..].starts_with(joins) {
            return Err("splits a grapheme");
        }

        let mut patches = Vec::new();
        let mut group = None;
        let mut start = 0;
        for s in &self.segments {
            let end = start + s.text.len();
            if start < range.end && end > range.start {
                if let Some(reason) = s.blocked {
                    return Err(reason);
                }
                if group.is_some_and(|g| g != s.group) {
                    return Err(s.boundary);
                }
                group = Some(s.group);
                let inner = range.start.saturating_sub(start)..range.end.min(end) - start;
                if s.text[inner.clone()].contains('\n') {
                    return Err("crosses a line break");
                }
                let offsets = xml::source_offsets(&self.parts[&s.part][s.src.clone()], &s.text)
                    .ok_or("source is not reversible")?;
                // The first piece receives the replacement. Later pieces are cut.
                patches.push(Patch {
                    part: s.part.clone(),
                    range: s.src.start + offsets(inner.start)..s.src.start + offsets(inner.end),
                    text: if patches.is_empty() {
                        text.to_owned()
                    } else {
                        String::new()
                    },
                });
            }
            start = end;
        }
        Ok(patches)
    }
}

/// Splice patches of one part into its source.
pub fn splice(source: &str, part: &str, patches: &[Patch], escape: fn(&str) -> String) -> String {
    let mut out = source.to_owned();
    let mut mine: Vec<&Patch> = patches.iter().filter(|p| p.part == part).collect();
    mine.sort_by_key(|p| std::cmp::Reverse(p.range.start));
    for p in mine {
        out.replace_range(p.range.clone(), &escape(&p.text));
    }
    out
}
