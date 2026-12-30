//! Editing the words of a Word file in place. Only the bytes of changed text
//! nodes are replaced. See docs/DOCUMENT_HANDLING.md.

use std::collections::BTreeMap;
use std::io::{Cursor, Read, Write};
use std::ops::Range;
use std::path::Path;
use std::sync::Arc;

use nativefy_core::Change;
use roxmltree::Node;
use zip::{ZipArchive, ZipWriter};

use crate::import::package::parse;
use crate::import::{ImportError, LeftOut, Prose, docx, summary};
use crate::{DocumentFile, MAX_BYTES, OpenError, disk, is_separator, open_regular, read_limited};

/// Largest Word file that is edited. It is held in memory.
pub(crate) const MAX_WORD: usize = 64 * 1024 * 1024;

/// Word pairs compared in one paragraph. Beyond, the change is one block.
const MAX_COMPARED: usize = 8_000_000;

/// An XML part without its byte order mark.
#[derive(Debug)]
pub struct Part {
    pub name: String,
    pub source: String,
}

/// A piece of the text that is the whole or a part of one text node.
#[derive(Clone, Debug)]
pub struct Span {
    /// Where it starts in the text.
    pub at: usize,
    /// Bytes at the start of the node that the text does not show.
    pub skip: usize,
    pub len: usize,
    pub part: usize,
    /// The node in the source of the part.
    pub raw: Range<usize>,
    /// Where to insert the attribute that keeps outer blanks.
    pub space: Option<usize>,
}

impl Span {
    fn range(&self) -> Range<usize> {
        self.at..self.at + self.len
    }
}

/// The Word file as it was opened. It never changes.
#[derive(Clone, Debug)]
pub struct Word(Arc<Inner>);

#[derive(Debug)]
struct Inner {
    package: Arc<Vec<u8>>,
    parts: Vec<Part>,
    text: String,
    spans: Vec<Span>,
    /// The spans of each region.
    groups: Vec<Range<usize>>,
    left_out: BTreeMap<LeftOut, usize>,
    insertions: bool,
    tracked: bool,
}

/// The ranges of the current text that may change, in order. Something that
/// must stay is between any two.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Regions(Vec<Range<usize>>);

pub(crate) fn is_word(path: &Path) -> bool {
    path.extension()
        .is_some_and(|extension| extension.eq_ignore_ascii_case("docx"))
}

/// The inner error says why the file can only be imported.
pub(crate) fn open(path: &Path) -> Result<Result<(DocumentFile, Word), &'static str>, ImportError> {
    if !is_word(path) {
        return Ok(Err("Nativefy cannot edit this format in place."));
    }
    let path = path.canonicalize()?;
    // Checked first, so that no device or pipe is ever opened.
    if !path.symlink_metadata()?.is_file() {
        return Err(OpenError::NotAFile.into());
    }
    let (mut file, metadata) = open_regular(&path)?;
    if !metadata.is_file() {
        return Err(OpenError::NotAFile.into());
    }
    let bytes = Arc::new(read_limited(&mut file, MAX_WORD)?);
    if bytes.len() > MAX_WORD {
        return Ok(Err("The Word file is too large to edit in place."));
    }
    let mut prose = Prose::default();
    let found = docx::read(Cursor::new(&bytes[..]), &mut prose)?;
    if found.signed {
        return Ok(Err("The Word file is signed. An edit would break that."));
    }
    if found.restricted {
        return Ok(Err("The author of the Word file restricted its editing."));
    }
    let text = prose.finish();
    if text.len() > MAX_BYTES {
        return Err(ImportError::TooLarge);
    }
    if text.trim().is_empty() {
        return Err(ImportError::Empty);
    }
    let spans = prose.spans;
    if spans.is_empty() {
        return Ok(Err("Nothing in the Word file can be edited in place."));
    }
    let mut groups: Vec<Range<usize>> = Vec::new();
    for (index, span) in spans.iter().enumerate() {
        match groups.last_mut() {
            Some(group) if spans[index - 1].range().end == span.at => group.end = index + 1,
            _ => groups.push(index..index + 1),
        }
    }
    let word = Word(Arc::new(Inner {
        package: Arc::clone(&bytes),
        parts: found.parts,
        text,
        spans,
        groups,
        left_out: prose.left_out,
        insertions: prose.insertions,
        tracked: found.tracked,
    }));
    let file = DocumentFile {
        disk: disk(&file, &metadata, bytes),
        path,
        bom: false,
    };
    Ok(Ok((file, word)))
}

impl Word {
    pub fn text(&self) -> &str {
        &self.0.text
    }

    /// What may change in the text as opened.
    pub fn regions(&self) -> Regions {
        let spans = &self.0.spans;
        let group = |group: &Range<usize>| spans[group.start].at..spans[group.end - 1].range().end;
        Regions(self.0.groups.iter().map(group).collect())
    }

    /// What the user should know, in one line for each fact.
    pub fn summary(&self) -> String {
        let first = "Word file, shown without its formatting. Saving keeps the formatting.";
        let mut lines = summary(first, &self.0.left_out, self.0.insertions);
        if self.0.tracked {
            lines.push_str("\nTrack Changes is on in this file. Edits made here are not tracked.");
        }
        lines
    }

    /// The package with `text` in place of the text as opened. Everything else
    /// is kept. `None` if that cannot be done and confirmed.
    pub(crate) fn render(&self, text: &str, regions: &Regions) -> Option<Arc<Vec<u8>>> {
        let inner = &*self.0;
        let before = self.regions().0;
        if !same_outside(&inner.text, &before, text, &regions.0) {
            return None;
        }
        // The new text of each changed node, by part and place.
        let mut nodes: Vec<BTreeMap<usize, String>> = vec![BTreeMap::new(); inner.parts.len()];
        let mut patches: Vec<Vec<(Range<usize>, String)>> = vec![Vec::new(); inner.parts.len()];
        for ((group, old), new) in inner.groups.iter().zip(&before).zip(&regions.0) {
            let (old, new) = (&inner.text[old.clone()], &text[new.clone()]);
            if old == new {
                continue;
            }
            let spans = &inner.spans[group.clone()];
            let start = spans[0].at;
            // Edits by span, in ranges of the span.
            let mut edits: Vec<Vec<(Range<usize>, String)>> = vec![Vec::new(); spans.len()];
            for (range, added) in differences(old, new) {
                let mut range = range.start + start..range.end + start;
                let mut added = added.to_owned();
                // Words added between a format and a blank have two places.
                // The one after the blank does not take that format.
                let ends = |at| spans.iter().any(|span| span.range().end == at);
                while range.is_empty()
                    && ends(range.start)
                    && let Some(c) = added.chars().next().filter(|c| c.is_whitespace())
                    && inner.text[range.start..start + old.len()].starts_with(c)
                {
                    added.remove(0);
                    added.push(c);
                    range = range.start + c.len_utf8()..range.end + c.len_utf8();
                }
                let touched = |span: &Span| {
                    if range.is_empty() {
                        // Typed text takes the format of what is before it.
                        (span.at < range.start || range.start == start)
                            && range.start <= span.range().end
                    } else {
                        span.at < range.end && range.start < span.range().end
                    }
                };
                let mut added = Some(added);
                for (index, span) in spans.iter().enumerate().filter(|(_, span)| touched(span)) {
                    let from = range.start.max(span.at) - span.at;
                    let to = range.end.min(span.range().end) - span.at;
                    edits[index].push((from..to.max(from), added.take().unwrap_or_default()));
                    if range.is_empty() {
                        break;
                    }
                }
                if added.is_some() {
                    return None;
                }
            }
            for (span, edits) in spans.iter().zip(edits) {
                if edits.is_empty() {
                    continue;
                }
                let raw = &inner.parts[span.part].source[span.raw.clone()];
                let decoded = decode(raw)?;
                let map = offsets(raw, &decoded)?;
                let patches = &mut patches[span.part];
                let mut whole = decoded.clone();
                for (range, added) in edits.iter().rev() {
                    let range = range.start + span.skip..range.end + span.skip;
                    whole.replace_range(range.clone(), added);
                    let place = span.raw.start + map[range.start]..span.raw.start + map[range.end];
                    patches.push((place, escape(added)));
                }
                if let Some(at) = span.space
                    && whole.trim() != whole
                {
                    patches.push((at..at, " xml:space=\"preserve\"".into()));
                }
                nodes[span.part].insert(span.raw.start, whole);
            }
        }
        let mut changed = BTreeMap::new();
        for (index, part) in inner.parts.iter().enumerate() {
            if patches[index].is_empty() {
                continue;
            }
            let mut source = part.source.clone();
            let patches = &mut patches[index];
            patches.sort_by_key(|(range, _)| std::cmp::Reverse((range.start, range.end)));
            for (range, added) in patches {
                source.replace_range(range.clone(), added);
            }
            if !same_but(&part.source, &source, &nodes[index]) {
                return None;
            }
            changed.insert(part.name.as_str(), source);
        }
        if changed.is_empty() {
            return Some(Arc::clone(&inner.package));
        }
        let package = repack(&inner.package, &changed)?;
        (package.len() <= MAX_WORD).then(|| Arc::new(package))
    }
}

impl Regions {
    /// The region that a change falls into. An insertion or a removal next to
    /// equal text has several places. The change is moved left to find one.
    fn find(&self, before: &str, range: &Range<usize>, inserted: &str) -> Option<usize> {
        let holds = |range: &Range<usize>| {
            let index = self.0.partition_point(|region| region.end < range.start);
            // An empty range at an end can belong to the next one only if they
            // touch, which they never do.
            self.0
                .get(index)
                .filter(|region| region.start <= range.start && range.end <= region.end)
                .map(|_| index)
        };
        let removed = before.get(range.clone())?;
        let moving = match (removed, inserted) {
            ("", "") => return None,
            ("", text) | (text, "") => text,
            _ => return holds(range),
        };
        let mut range = range.clone();
        for c in moving.chars().rev().cycle() {
            if let Some(index) = holds(&range) {
                return Some(index);
            }
            if !before[..range.start].ends_with(c) {
                return None;
            }
            range = range.start - c.len_utf8()..range.end - c.len_utf8();
        }
        None
    }

    /// Whether a user may make this change of `before`.
    pub fn allow(&self, before: &str, range: &Range<usize>, inserted: &str) -> bool {
        let odd =
            |c: char| c.is_control() || is_separator(c) || matches!(c, '\u{FFFE}' | '\u{FFFF}');
        !inserted.contains(odd) && self.find(before, range, inserted).is_some()
    }

    /// Like `allow` for an editor that only reports its whole text.
    pub fn allow_text(&self, before: &str, after: &str) -> bool {
        let (range, inserted) = difference(before, after);
        range.is_empty() && inserted.is_empty() || self.allow(before, &range, inserted)
    }

    /// Moves along with an edit, undo or redo. `before` is the text it changed.
    /// Nothing moves and false comes back if a change is outside.
    pub fn follow(&mut self, before: &str, changes: &[Change]) -> bool {
        let mut grown = vec![0isize; self.0.len()];
        for change in changes {
            let Some(index) = self.find(before, &change.range, &change.inserted) else {
                return false;
            };
            grown[index] += change.inserted.len() as isize - change.removed.len() as isize;
        }
        let mut shift = 0;
        for (region, grown) in self.0.iter_mut().zip(grown) {
            region.start = region.start.strict_add_signed(shift);
            shift += grown;
            region.end = region.end.strict_add_signed(shift);
        }
        true
    }

    /// Whether all of this range may change.
    pub fn hold(&self, range: &Range<usize>) -> bool {
        let index = self.0.partition_point(|region| region.end < range.end);
        self.0
            .get(index)
            .is_some_and(|region| region.start <= range.start)
    }
}

/// Whether all that is not in a region is the same.
fn same_outside(a: &str, a_regions: &[Range<usize>], b: &str, b_regions: &[Range<usize>]) -> bool {
    fn gaps<'t>(text: &'t str, regions: &[Range<usize>]) -> Option<Vec<&'t str>> {
        let mut end = 0;
        let mut gaps = Vec::with_capacity(regions.len() + 1);
        for region in regions {
            gaps.push(text.get(end..region.start)?);
            text.get(region.clone())?;
            end = region.end;
        }
        gaps.push(text.get(end..)?);
        Some(gaps)
    }
    let (a, b) = (gaps(a, a_regions), gaps(b, b_regions));
    a.is_some() && a == b
}

/// The one range that differs, and its new text.
fn difference<'t>(old: &str, new: &'t str) -> (Range<usize>, &'t str) {
    let start: usize = old
        .chars()
        .zip(new.chars())
        .take_while(|(a, b)| a == b)
        .map(|(c, _)| c.len_utf8())
        .sum();
    let end: usize = old[start..]
        .chars()
        .rev()
        .zip(new[start..].chars().rev())
        .take_while(|(a, b)| a == b)
        .map(|(c, _)| c.len_utf8())
        .sum();
    (start..old.len() - end, &new[start..new.len() - end])
}

/// Words, runs of blanks and single other characters.
fn words(text: &str) -> Vec<&str> {
    let kind = |c: char| match c {
        c if c.is_alphanumeric() => 1,
        c if c.is_whitespace() => 2,
        _ => 0,
    };
    let mut words = Vec::new();
    let mut start = 0;
    let mut last = 0;
    for (at, c) in text.char_indices() {
        if at > 0 && (kind(c) != last || kind(c) == 0) {
            words.push(&text[start..at]);
            start = at;
        }
        last = kind(c);
    }
    if start < text.len() {
        words.push(&text[start..]);
    }
    words
}

/// How sure it is that one word stands for the other. Zero if it does not.
/// A corrected word counts too, so that it keeps its format.
fn likeness(a: &str, b: &str) -> u32 {
    if a == b {
        return 2 * a.len() as u32;
    }
    let shorter = a.len().min(b.len());
    let start = a.bytes().zip(b.bytes()).take_while(|(a, b)| a == b).count();
    let end = a.bytes().rev().zip(b.bytes().rev());
    let end = end
        .take(shorter - start)
        .take_while(|(a, b)| a == b)
        .count();
    let word = a.chars().all(char::is_alphanumeric);
    if word && 2 * (start + end) >= a.len().max(b.len()) {
        (start + end) as u32
    } else {
        0
    }
}

/// Ranges of `old` and their new text, in order, with as much text as possible kept
/// in whole words.
fn differences<'t>(old: &str, new: &'t str) -> Vec<(Range<usize>, &'t str)> {
    let (middle, added) = difference(old, new);
    // Whole words around the change.
    let (a, b) = (words(old), words(new));
    let first = a.iter().zip(&b).take_while(|(a, b)| a == b).count();
    let rest = a.len().min(b.len()) - first;
    let last = a.iter().rev().zip(b.iter().rev());
    let last = last.take(rest).take_while(|(a, b)| a == b).count();
    let (a, b) = (&a[first..a.len() - last], &b[first..b.len() - last]);
    if a.len() < 2 || b.len() < 2 || a.len() * b.len() > MAX_COMPARED {
        return vec![(middle, added)];
    }
    // How much of the rest of both can be kept. Long words count more.
    let width = b.len() + 1;
    let mut longest = vec![0u32; (a.len() + 1) * width];
    for i in (0..a.len()).rev() {
        for j in (0..b.len()).rev() {
            let one = longest[(i + 1) * width + j].max(longest[i * width + j + 1]);
            let both = match likeness(a[i], b[j]) {
                0 => 0,
                like => longest[(i + 1) * width + j + 1] + like,
            };
            longest[i * width + j] = one.max(both);
        }
    }
    let prefix: usize = words(old)[..first].iter().map(|word| word.len()).sum();
    let (mut i, mut j) = (0, 0);
    let (mut from, mut to) = (prefix, prefix);
    let mut found = Vec::new();
    let (mut old_end, mut new_end) = (prefix, prefix);
    let mut close = |from: usize, old_end: usize, to: usize, new_end: usize| {
        let (range, added) = difference(&old[from..old_end], &new[to..new_end]);
        if !range.is_empty() || !added.is_empty() {
            found.push((range.start + from..range.end + from, added));
        }
    };
    while i < a.len() || j < b.len() {
        let like = match (a.get(i), b.get(j)) {
            (Some(a), Some(b)) => likeness(a, b),
            _ => 0,
        };
        if like > 0 && longest[i * width + j] == longest[(i + 1) * width + j + 1] + like {
            close(from, old_end, to, new_end);
            (from, to) = (old_end, new_end);
            old_end += a[i].len();
            new_end += b[j].len();
            close(from, old_end, to, new_end);
            (from, to) = (old_end, new_end);
            (i, j) = (i + 1, j + 1);
        } else if j == b.len()
            || i < a.len() && longest[(i + 1) * width + j] >= longest[i * width + j + 1]
        {
            old_end += a[i].len();
            i += 1;
        } else {
            new_end += b[j].len();
            j += 1;
        }
    }
    close(from, old_end, to, new_end);
    found
}

/// The text of a node without markup inside.
fn decode(raw: &str) -> Option<String> {
    let mut text = String::with_capacity(raw.len());
    let mut rest = raw;
    while let Some(c) = rest.chars().next() {
        let (c, length) = character(rest, c)?;
        text.push(c);
        rest = &rest[length..];
    }
    Some(text)
}

/// The first character of `raw` and the bytes it takes there.
fn character(raw: &str, first: char) -> Option<(char, usize)> {
    match first {
        '&' => {
            let end = raw.find(';')?;
            let c = match &raw[1..end] {
                "amp" => '&',
                "lt" => '<',
                "gt" => '>',
                "quot" => '"',
                "apos" => '\'',
                name => char::from_u32(match name.strip_prefix("#x") {
                    Some(digits) => u32::from_str_radix(digits, 16).ok()?,
                    None => name.strip_prefix('#')?.parse().ok()?,
                })?,
            };
            Some((c, end + 1))
        }
        // A comment or a CDATA section.
        '<' => None,
        c => Some((c, c.len_utf8())),
    }
}

/// For each byte offset of `text` its place in `raw`. `None` if the source
/// says the text in a way that this module does not know.
pub(crate) fn offsets(raw: &str, text: &str) -> Option<Vec<usize>> {
    let mut map = Vec::with_capacity(text.len() + 1);
    let mut at = 0;
    for expected in text.chars() {
        let rest = &raw[at..];
        let (c, length) = character(rest, rest.chars().next()?)?;
        if c != expected {
            return None;
        }
        map.resize(map.len() + c.len_utf8(), at);
        at += length;
    }
    map.push(at);
    (at == raw.len()).then_some(map)
}

fn escape(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}

/// Whether two sources differ only in the text of these nodes. The key is the
/// place of a text node in `old`.
fn same_but(old: &str, new: &str, nodes: &BTreeMap<usize, String>) -> bool {
    let (Ok(old), Ok(new)) = (parse(old), parse(new)) else {
        return false;
    };
    let text = |node: Node| -> String {
        node.children()
            .filter(Node::is_text)
            .filter_map(|child| child.text())
            .collect()
    };
    let mut left = nodes.len();
    let mut new = new.descendants().filter(Node::is_element);
    for a in old.descendants().filter(Node::is_element) {
        let Some(b) = new.next() else { return false };
        let changed = a
            .first_child()
            .filter(Node::is_text)
            .and_then(|child| nodes.get(&child.range().start));
        let expected = match changed {
            Some(expected) => {
                left -= 1;
                expected.clone()
            }
            None => text(a),
        };
        let attributes = |node: Node| -> Vec<(Option<String>, String, String)> {
            node.attributes()
                .filter(|attribute| changed.is_none() || attribute.name() != "space")
                .map(|attribute| {
                    (
                        attribute.namespace().map(str::to_owned),
                        attribute.name().to_owned(),
                        attribute.value().to_owned(),
                    )
                })
                .collect()
        };
        let depth = |node: Node| node.ancestors().count();
        if a.tag_name() != b.tag_name()
            || depth(a) != depth(b)
            || attributes(a) != attributes(b)
            || expected != text(b)
        {
            return false;
        }
    }
    left == 0 && new.next().is_none()
}

/// A package with these parts replaced. All others are copied as they are,
/// still compressed. Then both are compared.
fn repack(package: &[u8], changed: &BTreeMap<&str, String>) -> Option<Vec<u8>> {
    let mut old = ZipArchive::new(Cursor::new(package)).ok()?;
    let mut out = ZipWriter::new(Cursor::new(Vec::with_capacity(package.len())));
    out.set_raw_comment(old.comment().into()).ok()?;
    for index in 0..old.len() {
        let file = old.by_index_raw(index).ok()?;
        let name = file.name().ok()?.into_owned();
        let Some(source) = changed.get(name.as_str()) else {
            out.raw_copy_file(file).ok()?;
            continue;
        };
        let options = file.options();
        drop(file);
        let mut start = [0; 3];
        let marked =
            old.by_index(index).ok()?.read_exact(&mut start).is_ok() && start == crate::BOM;
        out.start_file(name, options).ok()?;
        if marked {
            out.write_all(crate::BOM).ok()?;
        }
        out.write_all(source.as_bytes()).ok()?;
    }
    let bytes = out.finish().ok()?.into_inner();

    let mut new = ZipArchive::new(Cursor::new(&bytes[..])).ok()?;
    if new.len() != old.len() {
        return None;
    }
    for index in 0..old.len() {
        let (name, facts) = facts(&mut old, index)?;
        let (new_name, new_facts) = self::facts(&mut new, index)?;
        if name != new_name {
            return None;
        }
        match changed.get(name.as_str()) {
            Some(source) => {
                let mut text = String::new();
                new.by_index(index).ok()?.read_to_string(&mut text).ok()?;
                if text.strip_prefix('\u{FEFF}').unwrap_or(&text) != source {
                    return None;
                }
            }
            None if facts != new_facts => return None,
            None => {}
        }
    }
    Some(bytes)
}

/// The name of an entry, and its checksum and sizes.
fn facts<R: Read + std::io::Seek>(
    zip: &mut ZipArchive<R>,
    index: usize,
) -> Option<(String, (u32, u64, u64))> {
    let file = zip.by_index_raw(index).ok()?;
    let name = file.name().ok()?.into_owned();
    Some((name, (file.crc32(), file.size(), file.compressed_size())))
}
