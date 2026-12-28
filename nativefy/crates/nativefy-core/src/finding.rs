use std::ops::Range;

use crate::{DocumentId, Generation, Proposal, Revision};

/// Groups of the coverage inventory in docs/LINGUISTIC_ENGINE.md.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Category {
    Mechanics,
    Agreement,
    VerbAndPhrase,
    LexicalContext,
    SentenceReview,
    RegionalConsistency,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Confidence {
    Tentative,
    Probable,
    High,
}

/// One alert on one revision of one document.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Finding {
    pub document: DocumentId,
    pub revision: Revision,
    pub generation: Generation,
    pub rule: String,
    pub rule_version: String,
    pub category: Category,
    pub confidence: Confidence,
    /// English text shown to the user.
    pub explanation: String,
    /// UTF-8 bytes of the snapshot text.
    pub range: Range<usize>,
    pub expected: String,
    /// Best first.
    pub replacements: Vec<String>,
    /// Never part of Fix all or autocorrect.
    pub manual_only: bool,
}

impl Finding {
    /// The edit for the replacement at this rank.
    pub fn proposal(&self, rank: usize) -> Option<Proposal> {
        Some(Proposal {
            document: self.document,
            revision: self.revision,
            generation: self.generation,
            range: self.range.clone(),
            expected: self.expected.clone(),
            replacement: self.replacements.get(rank)?.clone(),
        })
    }
}
