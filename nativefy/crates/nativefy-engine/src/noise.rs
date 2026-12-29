//! Drops alerts that are usually wrong on published prose.
//! Evidence and trade-offs are in docs/PROSE_REPORT.md.

use harper_core::spell::{Dictionary, FstDictionary};

use crate::text::starts_sentence;

/// Latin that running text uses without markup.
const LATIN: &[&str] = &[
    "al", "novo", "priori", "silico", "situ", "sp", "spp", "vitro", "vivo",
];

/// Correct in both dialects. The dictionary calls them regional or lacks them.
const CORRECT: &[&str] = &["analyses"];

const PREFIXES: &[&str] = &[
    "anti", "auto", "bio", "co", "counter", "cyber", "down", "electro", "epi", "extra", "geo",
    "hyper", "hypo", "immuno", "inter", "intra", "macro", "meta", "micro", "mono", "multi", "nano",
    "neuro", "non", "over", "photo", "poly", "post", "pre", "pro", "proto", "pseudo", "psycho",
    "re", "retro", "semi", "sero", "socio", "spatio", "sub", "super", "supra", "trans", "ultra",
    "under", "up",
];

/// A verb follows these, so "may effect" stays a finding.
const MODALS: &[&str] = &[
    "can", "cannot", "could", "may", "might", "must", "should", "will", "would",
];

/// Shorter remainders match typos by chance.
const MIN_STEM: usize = 5;
/// Most typos are this close to the intended word.
const MAX_DISTANCE: usize = 2;
/// A capitalized word this long and one edit from a known one is a typo.
const MIN_NAME: usize = 7;

/// Whether a High rule fired outside the plain cases its evidence covers.
/// Then a person decides. See docs/SAFE_RULES_REPORT.md.
pub(crate) fn is_unproven(rule: &str, flagged: &str, before: &str, after: &str) -> bool {
    let letters = |c: Option<char>| c.is_some_and(char::is_alphabetic);
    // A blank line ends the context, as in `is_noise`.
    let before = before.rsplit("\n\n").next().unwrap_or(before);
    match rule {
        // Longer runs may align columns. Single blanks may come before ".5".
        "Spaces" => {
            flagged != "  "
                || before.is_empty()
                || before.ends_with(char::is_whitespace)
                || after.is_empty()
                || after.starts_with(char::is_whitespace)
        }
        // "Duran Duran" and "Vulpes vulpes" are names, "P. p." is short for
        // one, and "in in-depth interviews" is right.
        "RepeatedWords" => {
            let mut words = flagged.split(' ');
            let first = words.next().unwrap_or("");
            let second = words.next().unwrap_or("");
            words.next().is_some()
                || first.to_lowercase() != second
                || !second.chars().all(char::is_alphabetic)
                || (first != second && !starts_sentence(before))
                || after.starts_with('-')
        }
        // How an acronym or a letter is read is unknown.
        "AnA" => {
            let next = after.strip_prefix(' ').unwrap_or("");
            let word = next.split(|c: char| !c.is_ascii_lowercase()).next();
            // "arm A and arm B" holds a letter.
            (flagged == "A" && !starts_sentence(before))
                || word.is_none_or(|word| word.len() < 3)
                || next[word.unwrap_or("").len()..].starts_with(char::is_alphanumeric)
        }
        // Only a blank before the comma. "f(x,y)" needs none after it.
        "CommaFixes" => {
            let mut left = before.chars().rev();
            let next = after
                .strip_prefix(", ")
                .and_then(|next| next.chars().next());
            flagged != " " || !(letters(left.next()) && letters(left.next()) && letters(next))
        }
        _ => false,
    }
}

pub(crate) fn is_noise(
    rule: &str,
    flagged: &str,
    before: &str,
    after: &str,
    new: &[String],
) -> bool {
    // A blank line ends the context, as it ends an analysis block.
    let before = before.rsplit("\n\n").next().unwrap_or(before);
    let previous = before.split_whitespace().next_back().unwrap_or("");
    let next = after.split_whitespace().next().unwrap_or("");
    match rule {
        "SpellCheck" => spelling(flagged, before, previous, new),
        // The noun after an adjective is taken for the verb, and back.
        "NounVerbConfusion" => {
            let word = flagged.to_lowercase();
            (word.starts_with("effect") && !MODALS.contains(&previous))
                || (word == "affect" && previous.eq_ignore_ascii_case("to"))
                || (word == "breathe" && previous.eq_ignore_ascii_case("to"))
        }
        "MassNouns" => {
            let last = flagged.split_whitespace().next_back().unwrap_or("");
            last.starts_with(char::is_uppercase)
                || ["ing", "ings", "ies"].iter().any(|end| last.ends_with(end))
                || ["one ", "both "]
                    .iter()
                    .any(|start| flagged.to_lowercase().starts_with(start))
        }
        // The full stop before it ends an abbreviation or a list number.
        "SentenceCapitalization" => {
            let word = previous.trim_start_matches(['(', '[', '"', '\u{201c}']);
            let stem = word.trim_end_matches('.');
            (!stem.is_empty() && stem.chars().all(|c| c.is_ascii_digit()))
                || LATIN.contains(&stem)
                || (stem.chars().count() <= 2 && stem.starts_with(char::is_uppercase))
        }
        // A list marker such as "(i)".
        "CapitalizePersonalPronouns" => after.starts_with(')'),
        "OrthographicConsistency" => flagged.chars().count() <= 3 || flagged == "murine",
        // "Polymerase I is" holds a number, not a pronoun.
        "PronounVerbAgreement" => {
            let mut words = before.split_whitespace().rev();
            words.next() == Some("I")
                && words.next().is_some_and(|word| {
                    word.ends_with("ase") || word.starts_with(char::is_uppercase)
                })
        }
        "AnA" => {
            let article = new.first().map_or("", |new| new.as_str());
            sounds(next).is_some_and(|sound| !article.eq_ignore_ascii_case(sound))
        }
        _ => false,
    }
}

/// The article for a word that Harper often misreads.
fn sounds(word: &str) -> Option<&'static str> {
    let word = word.trim_matches(|c: char| !c.is_alphanumeric());
    let first = word.chars().next()?;
    let second = word.chars().nth(1)?;
    if second.is_uppercase() || second.is_ascii_digit() {
        // Spelled out letter by letter.
        return Some(if "AEFHILMNORSX".contains(first) {
            "an"
        } else {
            "a"
        });
    }
    // "Ugandan" and "Ukrainian", not "Umbrian".
    (first == 'U' && "gkrst".contains(second)).then_some("a")
}

fn spelling(flagged: &str, before: &str, previous: &str, new: &[String]) -> bool {
    let lower = flagged.to_lowercase();
    if LATIN.contains(&lower.as_str()) || CORRECT.contains(&lower.as_str()) {
        return true;
    }
    // An initial, such as the one in "C. elegans" or "J. Smith".
    let letters = flagged.trim_end_matches('.').chars().count();
    if letters == 1 {
        return true;
    }
    let capital = flagged.starts_with(char::is_uppercase);
    if !capital && is_genus_initial(previous) {
        return true;
    }
    let regional = FstDictionary::curated().contains_word_str(&lower);
    if regional {
        return false;
    }
    let nearest = new
        .iter()
        .map(|word| distance(&lower, &word.to_lowercase()))
        .min()
        .unwrap_or(usize::MAX);
    if capital && !starts_sentence(before) {
        return letters < MIN_NAME || nearest > 1;
    }
    // One edit from a known word is a typo, as in "presense".
    nearest > MAX_DISTANCE || (nearest > 1 && has_known_stem(&lower))
}

/// "C." or "An."
fn is_genus_initial(word: &str) -> bool {
    let word = word.trim_start_matches(['(', '[']);
    word.strip_suffix('.')
        .is_some_and(|stem| stem.chars().count() <= 2 && stem.starts_with(char::is_uppercase))
}

fn has_known_stem(word: &str) -> bool {
    let dictionary = FstDictionary::curated();
    PREFIXES
        .iter()
        .filter_map(|prefix| word.strip_prefix(prefix))
        .any(|stem| stem.chars().count() >= MIN_STEM && dictionary.contains_exact_word_str(stem))
}

/// Edits between two words. A swap of neighbors is one edit.
fn distance(a: &str, b: &str) -> usize {
    let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    let mut older = Vec::new();
    let mut old: Vec<usize> = (0..=b.len()).collect();
    for i in 1..=a.len() {
        let mut row = vec![i];
        for j in 1..=b.len() {
            let mut best = (old[j] + 1)
                .min(row[j - 1] + 1)
                .min(old[j - 1] + usize::from(a[i - 1] != b[j - 1]));
            if i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1] {
                best = best.min(older[j - 2] + 1);
            }
            row.push(best);
        }
        older = std::mem::replace(&mut old, row);
    }
    old[b.len()]
}

#[cfg(test)]
mod tests {
    use super::distance;

    #[test]
    fn distance_counts_edits_and_swaps() {
        for (a, b, edits) in [
            ("teh", "the", 1),
            ("occured", "occurred", 1),
            ("same", "same", 0),
            ("", "abc", 3),
            ("kitten", "sitting", 3),
        ] {
            assert_eq!(distance(a, b), edits, "{a} {b}");
        }
    }
}
