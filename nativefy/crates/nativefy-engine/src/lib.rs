//! Offline analysis with an allowlist of Harper rules.
//! See docs/LINGUISTIC_ENGINE.md and docs/HARPER_AUDIT.md.

mod noise;
mod rules;
mod schedule;
mod text;

use std::collections::{BTreeMap, HashSet};
use std::ops::Range;

use harper_core::linting::{LintGroup, Suggestion};
use harper_core::parsers::PlainEnglish;
use harper_core::spell::{Dictionary, FstDictionary};
use nativefy_core::{Category, Confidence, Finding, OffsetIndex, Snapshot};

use rules::{REGIONAL_EXPLANATION, RULES, Rule, SPELLING};
pub use schedule::{
    Config, Incremental, Outcome, Project, Report, Request, Scheduler, blocks, full_pass,
};
use text::{Masked, Normalized};

const MAX_REPLACEMENTS: usize = 5;

/// Words that make "affect" a clinical noun.
const CLINICAL_AFFECT: &[&str] = &[
    "blunted",
    "congruent",
    "constricted",
    "flat",
    "inappropriate",
    "incongruent",
    "labile",
    "negative",
    "positive",
    "restricted",
];

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Dialect {
    #[default]
    American,
    British,
}

impl Dialect {
    fn harper(self) -> harper_core::Dialect {
        match self {
            Self::American => harper_core::Dialect::American,
            Self::British => harper_core::Dialect::British,
        }
    }

    fn other(self) -> harper_core::Dialect {
        match self {
            Self::American => Self::British.harper(),
            Self::British => Self::American.harper(),
        }
    }
}

/// Something the interface may advertise. Coverage of each one is partial.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Capability {
    pub category: Category,
    pub name: &'static str,
    /// Rule IDs as they appear in findings.
    pub rules: Vec<&'static str>,
}

pub fn capabilities(dialect: Dialect) -> Vec<Capability> {
    let mut list: Vec<Capability> = Vec::new();
    for rule in RULES {
        match list.iter_mut().find(|c| c.name == rule.capability) {
            Some(capability) => capability.rules.push(rule.name),
            None => list.push(Capability {
                category: rule.category,
                name: rule.capability,
                rules: vec![rule.name],
            }),
        }
    }
    list.push(Capability {
        category: Category::RegionalConsistency,
        name: match dialect {
            Dialect::American => "American spelling",
            Dialect::British => "British spelling",
        },
        rules: vec![SPELLING],
    });
    list
}

struct Lint {
    rule: &'static Rule,
    replacements: Vec<String>,
}

/// The version of the analysis engine.
pub fn analyzer_version() -> &'static str {
    harper_core::core_version()
}

/// Loads Harper on the first text and keeps it until `release`.
///
/// It is not `Send`. Create it on the worker thread that uses it, send
/// `Snapshot`s in and findings out.
pub struct Analyzer {
    dialect: Dialect,
    terms: HashSet<String>,
    group: Option<LintGroup>,
}

impl Analyzer {
    /// Loads nothing.
    pub fn new(dialect: Dialect) -> Self {
        Self {
            dialect,
            terms: HashSet::new(),
            group: None,
        }
    }

    pub fn dialect(&self) -> Dialect {
        self.dialect
    }

    /// The caller must also call `Document::advance_generation`.
    pub fn set_dialect(&mut self, dialect: Dialect) {
        if dialect != self.dialect {
            self.dialect = dialect;
            self.group = None;
        }
    }

    /// Words that are never reported as misspelled.
    pub fn set_personal_terms<T: AsRef<str>>(&mut self, terms: impl IntoIterator<Item = T>) {
        self.terms = terms
            .into_iter()
            .map(|term| text::nfc(term.as_ref()))
            .collect();
    }

    pub fn is_loaded(&self) -> bool {
        self.group.is_some()
    }

    /// Drops the rules and their caches and returns free heap to the system.
    /// Harper keeps its dictionary in statics until the process ends.
    pub fn release(&mut self) {
        self.group = None;
        trim_heap();
    }

    /// Findings for one block, or for any run of text.
    ///
    /// `prose` lists the parts to check. Text between them is hidden. A block
    /// must not share a sentence with text outside the call.
    ///
    /// # Panics
    /// If the ranges are unsorted, overlap or split a character.
    pub fn analyze(&mut self, snapshot: &Snapshot, prose: &[Range<usize>]) -> Vec<Finding> {
        let (Some(first), Some(last)) = (prose.first(), prose.last()) else {
            return Vec::new();
        };
        assert!(
            prose.windows(2).all(|pair| pair[0].end <= pair[1].start),
            "prose ranges must be sorted and disjoint"
        );
        let base = first.start;
        let source = &snapshot.text()[base..last.end];
        if source.trim().is_empty() {
            return Vec::new();
        }

        let between: Vec<Range<usize>> = prose
            .windows(2)
            .map(|pair| pair[0].end - base..pair[1].start - base)
            .filter(|gap| !gap.is_empty())
            .collect();
        let mut gaps = between.clone();
        gaps.extend(text::code(source));
        gaps.sort_by_key(|gap| gap.start);
        for i in 1..gaps.len() {
            gaps[i].start = gaps[i].start.max(gaps[i - 1].end);
            gaps[i].end = gaps[i].end.max(gaps[i].start);
        }
        let masked = text::mask(source, &gaps);
        let normalized = Normalized::new(&masked.text);
        let loading = self.group.is_none();

        let mut by_range: BTreeMap<(usize, usize), Vec<Lint>> = BTreeMap::new();
        for (range, lint) in self.lint(source, &masked, &normalized) {
            by_range
                .entry((range.start, range.end))
                .or_default()
                .push(lint);
        }
        // Building the dictionary leaves about 40 MB of free heap behind.
        if loading {
            trim_heap();
        }

        by_range
            .into_iter()
            // Blank parts of a gap are not masked and may still be reported.
            .filter(|((start, end), _)| !text::overlaps(&between, &(*start..*end)))
            .filter_map(|((start, end), lints)| {
                // Also checks the grapheme boundaries in the whole text.
                let proposal = snapshot.propose(base + start..base + end, "").ok()?;
                Some(self.finding(snapshot, proposal.range, proposal.expected, lints))
            })
            .collect()
    }

    /// Harper lints that survive the filters, in priority order for each range.
    fn lint(
        &mut self,
        source: &str,
        masked: &Masked,
        normalized: &Normalized,
    ) -> Vec<(Range<usize>, Lint)> {
        let dictionary = FstDictionary::curated();
        let dialect = self.dialect;
        let group = self.group.get_or_insert_with(|| {
            let mut group =
                LintGroup::new_curated_empty_config(dictionary.clone(), dialect.harper());
            for rule in RULES {
                group.config.set_rule_enabled(rule.name, true);
            }
            group
        });
        let document = harper_core::Document::new(&normalized.text, &PlainEnglish, &dictionary);
        let mut organized = group.organized_lints(&document);
        let offsets = OffsetIndex::new(&normalized.text);
        let skipped = text::skipped(source);

        let mut kept = Vec::new();
        for rule in RULES {
            for lint in organized.remove(rule.name).unwrap_or_default() {
                let Some(bytes) = offsets.byte_range(lint.span.start..lint.span.end) else {
                    continue;
                };
                let flagged = &normalized.text[bytes.clone()];
                let before = &normalized.text[..bytes.start];
                let after = &normalized.text[bytes.end..];
                let Some(range) = normalized.source(bytes.clone()) else {
                    continue;
                };
                if text::overlaps(&skipped, &range) || text::overlaps(&masked.hidden, &range) {
                    continue;
                }
                let spelling = rule.name == SPELLING;
                if !spelling && text::touches(&masked.text, &masked.opaque, &range) {
                    continue;
                }
                let intended = match rule.name {
                    "RepeatedWords" => {
                        let flagged = flagged.to_lowercase();
                        flagged == "had had" || flagged == "that that"
                    }
                    "NounVerbConfusion" => {
                        flagged.eq_ignore_ascii_case("affect")
                            && before
                                .split_whitespace()
                                .next_back()
                                .is_some_and(|word| CLINICAL_AFFECT.contains(&word))
                    }
                    // "a a" is a repetition, not a wrong article.
                    "AnA" => after.split_whitespace().next() == Some(flagged),
                    SPELLING => {
                        let quoted_title = flagged.starts_with(char::is_uppercase)
                            && text::in_quotes(before)
                            && dictionary.contains_word_str(flagged);
                        quoted_title || self.is_term(flagged, before)
                    }
                    _ => false,
                };
                if intended {
                    continue;
                }
                let capital = flagged.starts_with(char::is_uppercase);
                let replacements: Vec<String> = lint
                    .suggestions
                    .iter()
                    .map(|suggestion| {
                        let new = match suggestion {
                            Suggestion::ReplaceWith(new) => new.iter().collect(),
                            Suggestion::InsertAfter(new) => {
                                flagged.to_owned() + &new.iter().collect::<String>()
                            }
                            Suggestion::Remove => String::new(),
                        };
                        match new.as_str() {
                            // Harper copies the case of a lone "A".
                            "AN" => "An".to_owned(),
                            _ if capital => capitalize(&new),
                            _ => new,
                        }
                    })
                    .collect();
                if noise::is_noise(rule.name, flagged, before, after, &replacements) {
                    continue;
                }
                kept.push((range, Lint { rule, replacements }));
            }
        }
        kept
    }

    fn is_term(&self, flagged: &str, before: &str) -> bool {
        if self.terms.contains(flagged) {
            return true;
        }
        // A lowercase term also covers its form at the start of a sentence.
        let lower = flagged.to_lowercase();
        flagged == capitalize(&lower)
            && text::starts_sentence(before)
            && self.terms.contains(&lower)
    }

    fn finding(
        &self,
        snapshot: &Snapshot,
        range: Range<usize>,
        expected: String,
        lints: Vec<Lint>,
    ) -> Finding {
        let primary = lints[0].rule;
        // Other rules misread a bare "cant" as a verb.
        let used = if primary.name == "Cant" {
            1
        } else {
            lints.len()
        };
        let mut replacements: Vec<String> = Vec::new();
        for new in lints.into_iter().take(used).flat_map(|l| l.replacements) {
            if new != expected && !replacements.contains(&new) {
                replacements.push(new);
            }
        }
        replacements.truncate(MAX_REPLACEMENTS);

        let dictionary = FstDictionary::curated();
        let regional = primary.name == SPELLING && {
            let word: Vec<char> = text::nfc(&expected).to_lowercase().chars().collect();
            dictionary.get_word_metadata(&word).is_some_and(|meta| {
                meta.dialects.is_dialect_enabled(self.dialect.other())
                    && !meta.dialects.is_dialect_enabled(self.dialect.harper())
            })
        };
        let (category, explanation) = if regional {
            (Category::RegionalConsistency, REGIONAL_EXPLANATION)
        } else {
            (primary.category, primary.explanation)
        };
        Finding {
            document: snapshot.document(),
            revision: snapshot.revision(),
            generation: snapshot.generation(),
            rule: primary.name.to_owned(),
            rule_version: harper_core::core_version().to_owned(),
            category,
            confidence: primary.confidence,
            explanation: explanation.to_owned(),
            range,
            expected,
            replacements,
            manual_only: primary.confidence < Confidence::High,
        }
    }
}

fn trim_heap() {
    #[cfg(all(target_os = "linux", target_env = "gnu"))]
    // SAFETY: no preconditions. glibc only gives free pages back.
    unsafe {
        libc::malloc_trim(0);
    }
}

fn capitalize(word: &str) -> String {
    let mut chars = word.chars();
    chars.next().map_or_else(String::new, |first| {
        first.to_uppercase().chain(chars).collect()
    })
}
