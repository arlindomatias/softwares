//! Which bytes of a source are prose, found with pulldown-cmark offsets.

use std::ops::Range;

use nativefy_core::{EditError, Protection, Snapshot};
use pulldown_cmark::{Event, LinkType, Options, Parser, Tag, TagEnd};

use crate::Kind;

/// Both lists are sorted. Together they cover the text exactly once.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Projection {
    /// Text that may be analyzed and edited.
    pub prose: Vec<Range<usize>>,
    /// Markup, code, addresses, HTML and metadata. Use as protected ranges.
    pub protected: Vec<Range<usize>>,
}

impl Projection {
    /// The protected ranges for proposals on this snapshot. It must hold
    /// the projected text.
    pub fn protection(&self, snapshot: &Snapshot) -> Result<Protection, EditError> {
        Protection::new(snapshot, self.protected.clone())
    }
}

/// pulldown-cmark misreads a lone CR, so fences and front matter would pass
/// as prose. LF in its place keeps every offset.
pub(crate) fn normalized(text: &str) -> String {
    let mut chars = text.chars().peekable();
    std::iter::from_fn(|| {
        chars.next().map(|c| match c {
            '\r' if chars.peek() != Some(&'\n') => '\n',
            other => other,
        })
    })
    .collect()
}

pub(crate) fn parser(text: &str) -> Parser<'_> {
    Parser::new_ext(
        text,
        Options::ENABLE_TABLES
            | Options::ENABLE_FOOTNOTES
            | Options::ENABLE_STRIKETHROUGH
            | Options::ENABLE_TASKLISTS
            | Options::ENABLE_HEADING_ATTRIBUTES
            | Options::ENABLE_YAML_STYLE_METADATA_BLOCKS
            | Options::ENABLE_PLUSES_DELIMITED_METADATA_BLOCKS
            | Options::ENABLE_MATH
            | Options::ENABLE_GFM,
    )
}

/// Plain text is one prose range.
pub fn project(text: &str, kind: Kind) -> Projection {
    let prose = match kind {
        Kind::Text => std::iter::once(0..text.len())
            .filter(|range| !range.is_empty())
            .collect(),
        Kind::Markdown => markdown_prose(text),
    };
    let mut protected = Vec::new();
    let mut end = 0;
    for range in &prose {
        if end < range.start {
            protected.push(end..range.start);
        }
        end = range.end;
    }
    if end < text.len() {
        protected.push(end..text.len());
    }
    Projection { prose, protected }
}

/// Elements whose HTML content is not prose.
const RAW: [&str; 7] = ["code", "pre", "kbd", "samp", "var", "script", "style"];

fn markdown_prose(text: &str) -> Vec<Range<usize>> {
    let text = &normalized(text);
    let mut prose: Vec<Range<usize>> = Vec::new();
    // Open blocks or links without prose, and open raw HTML elements.
    let mut closed = 0usize;
    let mut links: Vec<bool> = Vec::new();
    let mut raw = 0usize;
    for (event, range) in parser(text).into_offset_iter() {
        match event {
            Event::Start(Tag::CodeBlock(_) | Tag::HtmlBlock | Tag::MetadataBlock(_)) => {
                closed += 1;
            }
            Event::End(TagEnd::CodeBlock | TagEnd::HtmlBlock | TagEnd::MetadataBlock(_)) => {
                closed -= 1;
            }
            Event::Start(Tag::Link { link_type, .. } | Tag::Image { link_type, .. }) => {
                // In these forms the text is also the address or the label.
                let fixed = !matches!(
                    link_type,
                    LinkType::Inline | LinkType::Reference | LinkType::ReferenceUnknown
                );
                links.push(fixed);
                closed += usize::from(fixed);
            }
            Event::End(TagEnd::Link | TagEnd::Image) => {
                closed -= usize::from(links.pop() == Some(true));
            }
            Event::InlineHtml(html) => {
                let tag = html.trim_start_matches('<');
                let (tag, closing) = match tag.strip_prefix('/') {
                    Some(tag) => (tag, true),
                    None => (tag, false),
                };
                let name: String = tag
                    .chars()
                    .take_while(char::is_ascii_alphanumeric)
                    .collect();
                if RAW.iter().any(|raw| name.eq_ignore_ascii_case(raw)) {
                    if closing {
                        raw = raw.saturating_sub(1);
                    } else if !html.ends_with("/>") {
                        raw += 1;
                    }
                }
            }
            // A raw element cannot reach past its block.
            Event::End(TagEnd::Paragraph | TagEnd::Heading(_) | TagEnd::Item) => raw = 0,
            // Escapes and entities differ from their source and stay protected.
            Event::Text(content)
                if closed == 0 && raw == 0 && text.get(range.clone()) == Some(&*content) =>
            {
                // An escaped character stays with its backslash.
                let mut range = range;
                let before = &text[..range.start];
                if (before.len() - before.trim_end_matches('\\').len()) % 2 == 1 {
                    range.start += content.chars().next().map_or(0, char::len_utf8);
                }
                match prose.last_mut() {
                    _ if range.is_empty() => {}
                    Some(last) if last.end >= range.start => last.end = last.end.max(range.end),
                    _ => prose.push(range),
                }
            }
            _ => {}
        }
    }
    without_addresses(text, prose)
}

/// Bare addresses are plain text to the parser.
fn without_addresses(text: &str, prose: Vec<Range<usize>>) -> Vec<Range<usize>> {
    let addresses = text
        .split(char::is_whitespace)
        // The text of a link ends before its destination.
        .flat_map(|word| word.split("]("))
        .filter(|word| is_address(word))
        .map(|word| {
            let start = word.as_ptr() as usize - text.as_ptr() as usize;
            start..start + word.len()
        });
    let mut addresses = addresses.peekable();
    let mut kept = Vec::new();
    for mut range in prose {
        while let Some(address) = addresses.peek() {
            if address.start >= range.end {
                break;
            }
            if address.end <= range.start {
                addresses.next();
                continue;
            }
            if range.start < address.start {
                kept.push(range.start..address.start);
            }
            range.start = address.end.min(range.end);
            if address.end > range.end {
                break;
            }
            addresses.next();
        }
        if !range.is_empty() {
            kept.push(range);
        }
    }
    kept
}

fn is_address(word: &str) -> bool {
    let word = word.trim_start_matches(|c: char| !c.is_alphanumeric());
    word.contains("://")
        || word.starts_with("www.")
        || word.starts_with("mailto:")
        || word.starts_with("doi:")
        || word
            .split_once('@')
            .is_some_and(|(user, host)| !user.is_empty() && host.contains('.'))
}

/// Whether two versions parse to the same structure, prose aside.
/// Check this before applying a replacement to Markdown. Plain text has none.
pub fn keeps_structure(kind: Kind, before: &str, after: &str) -> bool {
    kind == Kind::Text || structure(before) == structure(after)
}

fn structure(text: &str) -> Vec<String> {
    let text = &normalized(text);
    let mut all = Vec::new();
    let mut verbatim = 0usize;
    for event in parser(text) {
        match &event {
            Event::Start(Tag::CodeBlock(_) | Tag::HtmlBlock | Tag::MetadataBlock(_)) => {
                verbatim += 1;
            }
            Event::End(TagEnd::CodeBlock | TagEnd::HtmlBlock | TagEnd::MetadataBlock(_)) => {
                verbatim -= 1;
            }
            // The parser splits prose at many places, so it is left out.
            Event::Text(_) if verbatim == 0 => continue,
            _ => {}
        }
        all.push(format!("{event:?}"));
    }
    all
}
