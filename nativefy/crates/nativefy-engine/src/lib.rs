//! Offline analysis with an allowlist of Harper rules.
//! See docs/LINGUISTIC_ENGINE.md and docs/HARPER_AUDIT.md.

mod noise;
mod remote;
mod rules;
mod schedule;
mod text;

use std::collections::{BTreeMap, HashSet};
use std::ops::Range;
use std::sync::Arc;

use harper_core::linting::{LintGroup, Suggestion};
use harper_core::parsers::PlainEnglish;
use harper_core::spell::{Dictionary, FstDictionary};
use nativefy_core::{Category, Confidence, Finding, OffsetIndex, Snapshot};

pub use remote::{ENGINE_ARGUMENT, serve};
use rules::{REGIONAL_EXPLANATION, RULES, SPELLING, SUBSTITUTED};
pub use rules::{Rule, SUBSTITUTION};
pub use schedule::{
    Config, Incremental, Options, Outcome, Program, Project, Report, Request, Scheduler, Stop,
    blocks, full_pass, substitution_before,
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

/// Which findings are reported.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Rigor {
    /// High confidence only.
    Conservative,
    /// Also probable findings.
    #[default]
    Balanced,
    /// Also findings that are usually wrong on published prose.
    Strict,
}

impl Rigor {
    fn least(self) -> Confidence {
        match self {
            Self::Conservative => Confidence::High,
            Self::Balanced => Confidence::Probable,
            Self::Strict => Confidence::Tentative,
        }
    }
}

/// A literal replacement chosen by the user. Case counts.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Substitution {
    pub from: String,
    pub to: String,
}

impl Substitution {
    /// Why it cannot be used, for the user.
    pub fn problem(&self) -> Option<&'static str> {
        let from = text::nfc(&self.from);
        if self.from.trim().is_empty() || self.from.trim() != self.from {
            Some("The text to replace is empty or has outer spaces.")
        } else if [&self.from, &self.to]
            .iter()
            .any(|part| part.contains(char::is_control))
        {
            Some("Line breaks and tabs are not possible here.")
        } else if text::whole_words(&text::nfc(&self.to), &from)
            .next()
            .is_some()
        {
            // It would match its own result forever.
            Some("The replacement contains the text to replace.")
        } else {
            None
        }
    }
}

/// Every rule, in order of priority.
pub fn rules() -> &'static [Rule] {
    RULES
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
    confidence: Confidence,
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
    rigor: Rigor,
    disabled: HashSet<String>,
    substitutions: Vec<Substitution>,
    packs: Arc<[Arc<str>]>,
    group: Option<LintGroup>,
}

impl Analyzer {
    /// Loads nothing.
    pub fn new(dialect: Dialect) -> Self {
        Self {
            dialect,
            terms: HashSet::new(),
            rigor: Rigor::default(),
            disabled: HashSet::new(),
            substitutions: Vec::new(),
            packs: Arc::default(),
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

    pub fn set_rigor(&mut self, rigor: Rigor) {
        self.rigor = rigor;
    }

    /// Rule IDs that report nothing. Unknown ones do no harm.
    pub fn set_disabled_rules<T: Into<String>>(&mut self, rules: impl IntoIterator<Item = T>) {
        self.disabled = rules.into_iter().map(Into::into).collect();
    }

    /// Unusable ones are dropped.
    pub fn set_substitutions(&mut self, substitutions: &[Substitution]) {
        self.substitutions = usable(substitutions);
    }

    /// Words of language packs, one per line and sorted by bytes.
    pub fn set_packs(&mut self, packs: &Arc<[Arc<str>]>) {
        self.packs = Arc::clone(packs);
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

        let (between, masked) = mask(source, prose);
        let normalized = Normalized::new(&masked.text);
        let loading = self.group.is_none();

        let mut by_range: BTreeMap<(usize, usize), Vec<Lint>> = BTreeMap::new();
        let chosen = substitute(source, &masked, &normalized, &self.substitutions);
        for (range, lint) in chosen
            .into_iter()
            .chain(self.lint(source, &masked, &normalized))
        {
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
            if self.disabled.contains(rule.name) {
                continue;
            }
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
                let noise = noise::is_noise(rule.name, flagged, before, after, &replacements);
                let confidence = if noise {
                    Confidence::Tentative
                } else if noise::is_unproven(rule.name, flagged, before, after) {
                    rule.confidence.min(Confidence::Probable)
                } else {
                    rule.confidence
                };
                if confidence < self.rigor.least() {
                    continue;
                }
                kept.push((
                    range,
                    Lint {
                        rule,
                        confidence,
                        replacements,
                    },
                ));
            }
        }
        kept
    }

    fn is_term(&self, flagged: &str, before: &str) -> bool {
        if self.knows(flagged) {
            return true;
        }
        // A lowercase term also covers its form at the start of a sentence.
        let lower = flagged.to_lowercase();
        flagged == capitalize(&lower) && text::starts_sentence(before) && self.knows(&lower)
    }

    fn knows(&self, word: &str) -> bool {
        self.terms.contains(word) || self.packs.iter().any(|pack| listed(pack, word))
    }

    fn finding(
        &self,
        snapshot: &Snapshot,
        range: Range<usize>,
        expected: String,
        mut lints: Vec<Lint>,
    ) -> Finding {
        // The sort is stable, so rule order decides between equals.
        lints.sort_by_key(|lint| std::cmp::Reverse(lint.confidence));
        let (primary, confidence) = (lints[0].rule, lints[0].confidence);
        // Other rules misread a bare "cant" as a verb.
        let used = if ["Cant", SUBSTITUTION].contains(&primary.name) {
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
            confidence,
            explanation: explanation.to_owned(),
            range,
            expected,
            manual_only: confidence < Confidence::High || replacements.is_empty(),
            replacements,
        }
    }
}

/// Looks a word up in sorted lines. An index would cost more memory.
fn listed(pack: &str, word: &str) -> bool {
    let bytes = pack.as_bytes();
    let (mut low, mut high) = (0, bytes.len());
    while low < high {
        // The whole line around the middle. A line feed is never inside a
        // character.
        let middle = low + (high - low) / 2;
        let start = bytes[low..middle]
            .iter()
            .rposition(|&b| b == b'\n')
            .map_or(low, |at| low + at + 1);
        let end = bytes[middle..high]
            .iter()
            .position(|&b| b == b'\n')
            .map_or(high, |at| middle + at);
        match bytes[start..end].cmp(word.as_bytes()) {
            std::cmp::Ordering::Equal => return true,
            std::cmp::Ordering::Less => low = end + 1,
            std::cmp::Ordering::Greater => high = start,
        }
    }
    false
}

fn usable(substitutions: &[Substitution]) -> Vec<Substitution> {
    substitutions
        .iter()
        .filter(|substitution| substitution.problem().is_none())
        .cloned()
        .collect()
}

/// The gaps between the prose ranges, and the source with them and code hidden.
fn mask(source: &str, prose: &[Range<usize>]) -> (Vec<Range<usize>>, Masked) {
    let base = prose[0].start;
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
    (between, masked)
}

/// Where the user's substitutions apply. They may cover a whole gene name or
/// quantity, but never a part of a link, a path or other machine text.
fn substitute(
    source: &str,
    masked: &Masked,
    normalized: &Normalized,
    substitutions: &[Substitution],
) -> Vec<(Range<usize>, Lint)> {
    if substitutions.is_empty() {
        return Vec::new();
    }
    let skipped = text::skipped(source);
    let mut found = Vec::new();
    for Substitution { from, to } in substitutions {
        for bytes in text::whole_words(&normalized.text, &text::nfc(from)) {
            let Some(range) = normalized.source(bytes) else {
                continue;
            };
            if text::overlaps(&masked.hidden, &range)
                || text::splits_token(source, &skipped, &range)
            {
                continue;
            }
            found.push((
                range,
                Lint {
                    rule: &SUBSTITUTED,
                    confidence: SUBSTITUTED.confidence,
                    replacements: vec![to.clone()],
                },
            ));
        }
    }
    found
}

/// Returns free heap to the system.
pub fn trim_heap() {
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

#[cfg(test)]
mod tests {
    use super::listed;

    #[test]
    fn every_line_of_a_pack_is_found_and_nothing_else() {
        let words = ["Zea", "a", "ab", "abc", "b", "kinase", "α-actinin", "β"];
        for count in 0..=words.len() {
            for end in ["", "\n"] {
                let pack = words[..count].join("\n") + end;
                for (at, word) in words.iter().enumerate() {
                    assert_eq!(listed(&pack, word), at < count, "{word} in {pack:?}");
                }
                for other in ["A", "abcd", "kinas", "inase", "z", "a\nab"] {
                    assert!(!listed(&pack, other), "{other:?} in {pack:?}");
                }
            }
        }
    }
}
