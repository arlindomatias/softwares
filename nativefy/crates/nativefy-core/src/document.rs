use std::error::Error;
use std::fmt;
use std::ops::Range;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};

use unicode_segmentation::GraphemeCursor;

use crate::{Finding, OffsetIndex};

/// Unique within the process.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct DocumentId(u64);

/// Grows with every change of the text, including undo and redo.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Revision(u64);

/// Grows with every change of the analysis configuration.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Generation(u64);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EditError {
    WrongDocument,
    StaleRevision,
    StaleGeneration,
    /// The protected ranges belong to another document or revision.
    StaleProtection,
    OutOfBounds,
    SplitsScalar,
    SplitsGrapheme,
    /// The range no longer holds the expected text.
    TextMismatch,
    Protected,
    Overlap,
}

impl fmt::Display for EditError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::WrongDocument => "the edit belongs to another document",
            Self::StaleRevision => "the text changed since this edit was proposed",
            Self::StaleGeneration => "the settings changed since this edit was proposed",
            Self::StaleProtection => "the protected ranges do not match the current text",
            Self::OutOfBounds => "the range is outside the text",
            Self::SplitsScalar => "the range splits a Unicode scalar",
            Self::SplitsGrapheme => "the range splits a grapheme cluster",
            Self::TextMismatch => "the range does not hold the expected text",
            Self::Protected => "the edit touches protected text",
            Self::Overlap => "two edits overlap",
        })
    }
}

impl Error for EditError {}

/// The text of one revision. Clones share the text.
#[derive(Clone)]
pub struct Snapshot {
    document: DocumentId,
    revision: Revision,
    generation: Generation,
    text: Arc<String>,
}

impl Snapshot {
    pub fn document(&self) -> DocumentId {
        self.document
    }

    pub fn revision(&self) -> Revision {
        self.revision
    }

    pub fn generation(&self) -> Generation {
        self.generation
    }

    pub fn text(&self) -> &str {
        &self.text
    }

    /// Build once and reuse for all findings of this snapshot.
    pub fn offsets(&self) -> OffsetIndex<'_> {
        OffsetIndex::new(&self.text)
    }

    pub fn propose(
        &self,
        range: Range<usize>,
        replacement: impl Into<String>,
    ) -> Result<Proposal, EditError> {
        check_graphemes(&self.text, &range)?;
        Ok(Proposal {
            document: self.document,
            revision: self.revision,
            generation: self.generation,
            expected: self.text[range.clone()].to_owned(),
            range,
            replacement: replacement.into(),
        })
    }
}

/// A suggested edit. Nothing in it is trusted until applied.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Proposal {
    pub document: DocumentId,
    pub revision: Revision,
    pub generation: Generation,
    pub range: Range<usize>,
    pub expected: String,
    pub replacement: String,
}

/// Byte ranges of one revision that proposals must not change.
pub struct Protection {
    document: DocumentId,
    revision: Revision,
    ranges: Vec<Range<usize>>,
}

impl Protection {
    /// Empty ranges protect nothing and are dropped.
    pub fn new(snapshot: &Snapshot, mut ranges: Vec<Range<usize>>) -> Result<Self, EditError> {
        for range in &ranges {
            check_scalars(&snapshot.text, range)?;
        }
        ranges.retain(|range| !range.is_empty());
        Ok(Self {
            document: snapshot.document,
            revision: snapshot.revision,
            ranges,
        })
    }

    /// A replacement may share an edge. An insertion may not.
    fn forbids(&self, edit: &Range<usize>) -> bool {
        self.ranges.iter().any(|kept| {
            if edit.is_empty() {
                kept.start <= edit.start && edit.start <= kept.end
            } else {
                edit.start < kept.end && kept.start < edit.end
            }
        })
    }
}

/// One replaced span.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Change {
    /// Bytes of the text before the transaction.
    pub range: Range<usize>,
    pub removed: String,
    pub inserted: String,
}

/// What one edit, batch, undo or redo did. Changes are sorted and disjoint.
/// An edit that changes nothing has no changes and keeps the revision.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Transaction {
    document: DocumentId,
    before: Revision,
    after: Revision,
    changes: Vec<Change>,
}

impl Transaction {
    pub fn before(&self) -> Revision {
        self.before
    }

    pub fn after(&self) -> Revision {
        self.after
    }

    pub fn changes(&self) -> &[Change] {
        &self.changes
    }

    /// The range of the finding after this transaction.
    /// `None` if it is from another revision or a change overlaps or touches it.
    pub fn rebase(&self, finding: &Finding) -> Option<Range<usize>> {
        if finding.document != self.document || finding.revision != self.before {
            return None;
        }
        let range = &finding.range;
        let (mut added, mut removed) = (0, 0);
        for change in &self.changes {
            if change.range.end < range.start {
                added += change.inserted.len();
                removed += change.removed.len();
            } else if change.range.start <= range.end {
                return None;
            }
        }
        Some(range.start + added - removed..range.end + added - removed)
    }
}

/// An editable buffer with its history.
pub struct Document {
    id: DocumentId,
    revision: Revision,
    generation: Generation,
    text: Arc<String>,
    undo: Vec<Vec<Change>>,
    redo: Vec<Vec<Change>>,
    /// The last undo step is typing that may still grow.
    typing: bool,
}

impl Document {
    /// Keeps the bytes as given, including a BOM and any line endings.
    pub fn new(text: impl Into<String>) -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        Self {
            id: DocumentId(NEXT.fetch_add(1, Ordering::Relaxed)),
            revision: Revision(0),
            generation: Generation(0),
            text: Arc::new(text.into()),
            undo: Vec::new(),
            redo: Vec::new(),
            typing: false,
        }
    }

    pub fn id(&self) -> DocumentId {
        self.id
    }

    pub fn revision(&self) -> Revision {
        self.revision
    }

    pub fn generation(&self) -> Generation {
        self.generation
    }

    pub fn text(&self) -> &str {
        &self.text
    }

    pub fn snapshot(&self) -> Snapshot {
        Snapshot {
            document: self.id,
            revision: self.revision,
            generation: self.generation,
            text: Arc::clone(&self.text),
        }
    }

    /// Call when the dialect, profile, pack or rules change.
    pub fn advance_generation(&mut self) {
        self.generation.0 += 1;
    }

    /// A user edit. It may split a grapheme and ignores protection.
    pub fn edit(
        &mut self,
        range: Range<usize>,
        replacement: impl Into<String>,
    ) -> Result<Transaction, EditError> {
        check_scalars(&self.text, &range)?;
        let change = Change {
            removed: self.text[range.clone()].to_owned(),
            range,
            inserted: replacement.into(),
        };
        Ok(self.record(vec![change]))
    }

    /// A user edit made by an editor that only reports its whole text.
    /// Records the single span between the common start and end.
    pub fn replace_text(&mut self, new: &str) -> Transaction {
        let old: &str = &self.text;
        let mut start = common(old.bytes(), new.bytes());
        while !old.is_char_boundary(start) {
            start -= 1;
        }
        let mut end = common(old[start..].bytes().rev(), new[start..].bytes().rev());
        while !old.is_char_boundary(old.len() - end) {
            end -= 1;
        }
        let change = Change {
            range: start..old.len() - end,
            removed: old[start..old.len() - end].to_owned(),
            inserted: new[start..new.len() - end].to_owned(),
        };
        self.record(vec![change])
    }

    /// Like `replace_text` for typed characters. Adjacent insertions join
    /// one undo step. Typed whitespace ends the step.
    pub fn type_text(&mut self, new: &str) -> Transaction {
        let open = self.typing;
        let transaction = self.replace_text(new);
        let [change] = transaction.changes() else {
            return transaction;
        };
        if open && change.removed.is_empty() {
            let len = self.undo.len();
            if let [.., previous, _] = &mut self.undo[..]
                && let [group] = &mut previous[..]
                && group.range.start + group.inserted.len() == change.range.start
                && (!group.inserted.ends_with(char::is_whitespace)
                    || change.inserted.chars().all(char::is_whitespace))
            {
                group.inserted.push_str(&change.inserted);
                self.undo.truncate(len - 1);
            }
        }
        self.typing = true;
        transaction
    }

    /// The next typed text starts a new undo step. Call after a pause or a
    /// caret move.
    pub fn break_undo_group(&mut self) {
        self.typing = false;
    }

    pub fn apply(
        &mut self,
        proposal: &Proposal,
        protection: &Protection,
    ) -> Result<Transaction, EditError> {
        self.apply_all(std::slice::from_ref(proposal), protection)
    }

    /// All or nothing, as one undo step.
    pub fn apply_all(
        &mut self,
        proposals: &[Proposal],
        protection: &Protection,
    ) -> Result<Transaction, EditError> {
        for proposal in proposals {
            self.check(proposal, protection)?;
        }
        let mut sorted: Vec<&Proposal> = proposals.iter().collect();
        sorted.sort_by_key(|p| (p.range.start, p.range.end));
        // Equal starts have no defined order.
        if sorted.windows(2).any(|pair| {
            pair[1].range.start < pair[0].range.end || pair[1].range.start == pair[0].range.start
        }) {
            return Err(EditError::Overlap);
        }
        let changes = sorted
            .into_iter()
            .map(|p| Change {
                range: p.range.clone(),
                removed: p.expected.clone(),
                inserted: p.replacement.clone(),
            })
            .collect();
        Ok(self.record(changes))
    }

    fn check(&self, proposal: &Proposal, protection: &Protection) -> Result<(), EditError> {
        if proposal.document != self.id {
            return Err(EditError::WrongDocument);
        }
        if proposal.revision != self.revision {
            return Err(EditError::StaleRevision);
        }
        if proposal.generation != self.generation {
            return Err(EditError::StaleGeneration);
        }
        if protection.document != self.id || protection.revision != self.revision {
            return Err(EditError::StaleProtection);
        }
        check_graphemes(&self.text, &proposal.range)?;
        if self.text[proposal.range.clone()] != proposal.expected {
            return Err(EditError::TextMismatch);
        }
        if protection.forbids(&proposal.range) {
            return Err(EditError::Protected);
        }
        Ok(())
    }

    /// Undoes one call, or one group of typing.
    pub fn undo(&mut self) -> Option<Transaction> {
        self.typing = false;
        let step = self.undo.pop()?;
        let transaction = self.commit(invert(&step));
        self.redo.push(step);
        Some(transaction)
    }

    pub fn redo(&mut self) -> Option<Transaction> {
        self.typing = false;
        let step = self.redo.pop()?;
        let transaction = self.commit(step.clone());
        self.undo.push(step);
        Some(transaction)
    }

    fn record(&mut self, mut changes: Vec<Change>) -> Transaction {
        changes.retain(|change| change.removed != change.inserted);
        if !changes.is_empty() {
            self.typing = false;
            self.redo.clear();
            self.undo.push(changes.clone());
        }
        self.commit(changes)
    }

    fn commit(&mut self, changes: Vec<Change>) -> Transaction {
        let before = self.revision;
        if !changes.is_empty() {
            let mut text = String::with_capacity(self.text.len());
            let mut copied = 0;
            for change in &changes {
                text.push_str(&self.text[copied..change.range.start]);
                text.push_str(&change.inserted);
                copied = change.range.end;
            }
            text.push_str(&self.text[copied..]);
            self.text = Arc::new(text);
            self.revision.0 += 1;
        }
        Transaction {
            document: self.id,
            before,
            after: self.revision,
            changes,
        }
    }
}

fn invert(changes: &[Change]) -> Vec<Change> {
    let (mut added, mut removed) = (0, 0);
    changes
        .iter()
        .map(|change| {
            let start = change.range.start + added - removed;
            added += change.inserted.len();
            removed += change.removed.len();
            Change {
                range: start..start + change.inserted.len(),
                removed: change.inserted.clone(),
                inserted: change.removed.clone(),
            }
        })
        .collect()
}

fn common(a: impl Iterator<Item = u8>, b: impl Iterator<Item = u8>) -> usize {
    a.zip(b).take_while(|(a, b)| a == b).count()
}

fn check_scalars(text: &str, range: &Range<usize>) -> Result<(), EditError> {
    if range.start > range.end || range.end > text.len() {
        return Err(EditError::OutOfBounds);
    }
    if !text.is_char_boundary(range.start) || !text.is_char_boundary(range.end) {
        return Err(EditError::SplitsScalar);
    }
    Ok(())
}

fn check_graphemes(text: &str, range: &Range<usize>) -> Result<(), EditError> {
    check_scalars(text, range)?;
    for offset in [range.start, range.end] {
        // The whole text is one chunk, so no more context is ever requested.
        let boundary = GraphemeCursor::new(offset, text.len(), true).is_boundary(text, 0);
        if boundary != Ok(true) {
            return Err(EditError::SplitsGrapheme);
        }
    }
    Ok(())
}
